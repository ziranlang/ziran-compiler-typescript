/* Checked JavaScript has two CommonJS declaration forms. Replacing the
 * exported value conflicts with declaring individual exported properties,
 * even when the property was declared before the replacement. */
typedef struct JsExportRef {
  Node *node;
  int write;
  struct JsExportRef *next;
} JsExportRef;

typedef struct {
  Node *assignment;
  JsExportRef *values, *accesses;
  int named;
} JsExports;

static int js_identifier(Node *n, const char *name) {
  return n && n->kind == N_NAME && n->text && !strcmp(n->text, name);
}

static const char *js_member(Node *n) {
  if (n && n->kind == N_GET) {
    return n->text;
  }
  if (n && n->kind == N_INDEX && n->b && n->b->kind == N_STRING) {
    return n->b->text;
  }
  return NULL;
}

static int js_module_exports(Node *n) {
  const char *key = js_member(n);
  return key && !strcmp(key, "exports") && js_identifier(n->a, "module");
}

static int js_exports_receiver(Node *n) {
  return js_identifier(n, "exports") || js_module_exports(n);
}

static int js_export_property(Node *n) {
  return n &&
         (js_member(n) || (n->kind == N_INDEX && n->b && n->b->kind == N_NUMBER)) &&
         js_exports_receiver(n->a);
}

static void js_export_ref(JsExportRef **head, Node *node, int write) {
  JsExportRef *ref = source_alloc(node->source->arena, sizeof *ref);
  ref->node = node;
  ref->write = write;
  ref->next = *head;
  *head = ref;
}

/* A function declaration can acquire static properties through assignments.
 * Resolve these before checking accesses that precede module.exports. */
static int js_function_excludes(Node *root, const char *name, const char *key) {
  int declared = 0;
  for (Node *item = root->items; item; item = item->next) {
    if (item->kind == N_FUNCTION && item->text && !strcmp(item->text, name) &&
        !(item->flags & F_CLASS)) {
      declared = 1;
    }
    if (item->kind == N_EXPR && item->a && item->a->kind == N_BINARY &&
        !strcmp(item->a->text, "=")) {
      Node *left = item->a->a;
      if ((left->kind == N_GET || left->kind == N_INDEX) &&
          js_identifier(left->a, name) &&
          (!js_member(left) || !strcmp(js_member(left), key))) {
        return 0;
      }
    }
  }
  static const char *const members[] = {"prototype", "length", "name",
                                        "apply",     "bind",   "call",
                                        "arguments", "caller", NULL};
  for (int i = 0; members[i]; i++) {
    if (!strcmp(key, members[i])) {
      return 0;
    }
  }
  return declared;
}

static void js_export_access(Node *root, JsExportRef *values, Node *access) {
  const char *key = js_member(access);
  if (!key || !js_export_property(access)) {
    return;
  }
  /* Multiple replacements contribute to the same export. Diagnose a
   * missing member only when every known shape excludes it. */
  for (; values; values = values->next) {
    Node *literal = values->node;
    if (literal->kind == N_NAME && js_function_excludes(root, literal->text, key)) {
      continue;
    }
    if (literal->kind != N_OBJECT) {
      return;
    }
    for (Node *field = literal->items; field; field = field->next) {
      char number[48];
      size_t length;
      const char *name = literal_key(field, number, &length);
      if (!name || (length == strlen(key) && !memcmp(name, key, length))) {
        return;
      }
    }
  }
  static const char *const inherited[] = {
      "constructor",    "toString",      "toLocaleString",       "valueOf",
      "hasOwnProperty", "isPrototypeOf", "propertyIsEnumerable", NULL};
  for (int i = 0; inherited[i]; i++) {
    if (!strcmp(key, inherited[i])) {
      return;
    }
  }
  if (access->kind == N_GET) {
    source_diagnostic(access->source, access->name_start,
                      "TS2339: Property '%s' does not exist on the exported object.",
                      key);
  } else if (access->source->arena->no_implicit_any) {
    source_diagnostic(access->source, access->start,
                      "TS7053: Cannot index the exported object with '%s'.", key);
  }
}

static void js_export_expression(JsExports *state, Node *expr) {
  while (expr && expr->kind == N_BINARY && !strcmp(expr->text, "=")) {
    Node *left = expr->a;
    if (js_module_exports(left) && !js_identifier(expr->b, "exports")) {
      if (!state->assignment) {
        state->assignment = expr;
      }
      Node *value = expr->b;
      while (value->kind == N_BINARY && !strcmp(value->text, "=")) {
        value = value->b;
      }
      js_export_ref(&state->values, value, 0);
    } else if (js_export_property(left)) {
      js_export_ref(&state->accesses, left, 1);
      state->named = 1;
    }
    expr = expr->b;
  }
  if (js_export_property(expr)) {
    js_export_ref(&state->accesses, expr, 0);
  }
  if (expr && expr->kind == N_CALL && js_member(expr->a) &&
      !strcmp(js_member(expr->a), "defineProperty") &&
      js_identifier(expr->a->a, "Object") && js_exports_receiver(expr->items) &&
      expr->items->next && expr->items->next->kind == N_STRING &&
      expr->items->next->next) {
    state->named = 1;
  }
}

static void js_export_statements(JsExports *state, Node *item) {
  for (; item; item = item->next) {
    if (item->kind == N_BLOCK) {
      js_export_statements(state, item->items);
    } else if (item->kind == N_IF) {
      js_export_statements(state, item->b);
      js_export_statements(state, item->c);
    } else if (item->kind == N_VARIABLES) {
      for (Node *part = item->items; part; part = part->next) {
        js_export_expression(state, part->b);
      }
    } else if (item->kind == N_EXPR) {
      js_export_expression(state, item->a);
    }
  }
}

static void js_check_exports(Node *root) {
  for (Node *item = root->items; item; item = item->next) {
    if (item->kind == N_IMPORT || item->kind == N_EXPORT || (item->flags & F_EXPORT)) {
      return;
    }
  }
  JsExports state = {0};
  js_export_statements(&state, root->items);
  if (!state.assignment) {
    return;
  }
  Node *target = state.assignment->a;
  Node *value = state.assignment->b;
  int circular = !state.values->next && js_export_property(value);
  if (circular && value->kind == N_GET) {
    source_diagnostic(target->source, target->start,
                      "TS2303: Circular definition of import alias 'export='.");
  }
  if (state.named) {
    source_diagnostic(target->source, target->start,
                      "TS2309: An export assignment cannot be used in a module with "
                      "other exported elements.");
  }
  if (circular && target->source->arena->no_implicit_any && value->kind == N_INDEX) {
    source_diagnostic(target->source, target->start,
                      "TS7022: Export implicitly has type 'any' because it references "
                      "itself in its initializer.");
  }
  for (JsExportRef *ref = state.accesses; ref; ref = ref->next) {
    Node *access = ref->node;
    if (circular && access->start < target->start && ref->write &&
        target->source->arena->no_implicit_any) {
      source_diagnostic(access->source, access->start,
                        "TS7022: Exported property implicitly has type 'any' because "
                        "its initializer is circular.");
    }
    js_export_access(root, state.values, access);
  }
}
