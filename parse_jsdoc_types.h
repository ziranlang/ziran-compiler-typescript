/* Bindings are local to the checked JavaScript block. Keep annotations off
 * executable nodes: a JSDoc type never changes JavaScript lowering. */
typedef struct DocBinding {
  const char *name;
  Node *type, *value, *params;
  struct DocBinding *next;
} DocBinding;

static DocBinding *doc_binding(Parser *p, const char *name) {
  for (DocBinding *v = p->doc_values; v; v = v->next) {
    if (name && !strcmp(v->name, name)) {
      return v;
    }
  }
  return NULL;
}

/* Resolve assignment targets after the binder has seen forward declarations.
 * A chained assignment may begin inside a variable initializer. */
static void doc_writes(Parser *p, Node *expr) {
  if (p->function_depth || p->statement_depth > 1) {
    return;
  }
  for (; expr && expr->kind == N_BINARY && parse_assignment_operator(expr->text);
       expr = expr->b) {
    Node *root = expr->a;
    while (root && (root->kind == N_GET || root->kind == N_INDEX)) {
      root = root->a;
    }
    if (!root || root->kind != N_NAME || !strcmp(root->text, "this") ||
        !strcmp(root->text, "super") || !strcmp(root->text, "globalThis") ||
        (root != expr->a &&
         (!strcmp(root->text, "module") || !strcmp(root->text, "exports")))) {
      continue;
    }
    Node *ref = source_node(root->source, N_NAME, root->start);
    ref->text = root->text;
    ref->a = root;
    ref->next = root->source->jsdoc_references;
    root->source->jsdoc_references = ref;
  }
}

static DocBinding *doc_bind(Parser *p, const char *name, Node *value) {
  if (!name) {
    return NULL;
  }
  doc_writes(p, value);
  DocBinding *v = source_alloc(p->lex.source->arena, sizeof *v);
  *v = (DocBinding){.name = name, .value = value, .next = p->doc_values};
  p->doc_values = v;
  return v;
}

/* A var's type depends on both branches of a logical initializer. Stop at
 * other expressions: a reference inside a deferred body need not be cyclic. */
static int doc_reads_self(Node *value, const char *name) {
  if (!value) {
    return 0;
  }
  if (value->kind == N_NAME) {
    return !strcmp(value->text, name);
  }
  return value->kind == N_BINARY &&
         (!strcmp(value->text, "||") || !strcmp(value->text, "??") ||
          !strcmp(value->text, "&&")) &&
         (doc_reads_self(value->a, name) || doc_reads_self(value->b, name));
}

static Node *doc_alias(Parser *p, const char *name) {
  for (Node *alias = p->doc_types; alias; alias = alias->next) {
    if (!strcmp(alias->text, name)) {
      return alias;
    }
  }
  return NULL;
}

/* JSDoc puts the constraint before the parameter and brackets around a
 * parameter with a default. Multiple tags form a single ordered list. */
static const char *doc_template(Source *s, const char *at, const char *end, Node **head,
                                Node **tail) {
  Node *constraint = NULL;
  if (at < end && *at == '{') {
    const char *close = doc_close(at + 1, end);
    if (close == end) {
      return end;
    }
    const char *begin = at + 1;
    at = doc_space(close + 1, end);
    if (at < end && *at != '@') {
      constraint = doc_type(s, begin, close);
    }
  }
  while (at < end) {
    int optional = *at == '[';
    if (optional) {
      at = doc_space(at + 1, end);
    }
    if (end - at > 5 && !memcmp(at, "const", 5) && isspace((unsigned char)at[5])) {
      at = doc_space(at + 5, end);
    }
    Node *param = source_node(s, N_TYPE_PARAMETER, at - s->text);
    param->annotation = constraint;
    constraint = NULL;
    const char *last = doc_name(at, end);
    while (last < end && isspace((unsigned char)*last) &&
           ((last - at == 2 && !memcmp(at, "in", 2)) ||
            (last - at == 3 && !memcmp(at, "out", 3)))) {
      param->flags |= last - at == 2 ? F_VARIANCE_IN : F_VARIANCE_OUT;
      at = doc_space(last, end);
      last = doc_name(at, end);
    }
    if (last == at) {
      break;
    }
    param->text = source_text(s->arena, at, last - at);
    at = doc_space(last, end);
    if (optional && at < end && *at == '=') {
      const char *begin = ++at;
      int depth = 1;
      while (at < end && depth) {
        if (*at == '[') {
          depth++;
        }
        if (*at == ']') {
          depth--;
        }
        at++;
      }
      if (!depth) {
        param->a = doc_type(s, begin, at - 1);
      }
    }
    parse_append(head, tail, param);
    if (at == end || *at != ',') {
      break;
    }
    at = doc_space(at + 1, end);
  }
  return at;
}

/* Instantiate without mutating a reusable typedef or linking an argument's
 * siblings into a tuple. Defaults see only earlier bindings. */
static Node *doc_substitute(Node *type, Node *args, unsigned depth) {
  if (!type || depth >= 64) {
    return NULL;
  }
  Node *node = source_node(type->source, type->kind, type->start);
  if (type->kind == N_TYPE_NAME && !type->items) {
    for (Node *arg = args; arg; arg = arg->next) {
      if (!strcmp(type->text, arg->text)) {
        if (!arg->annotation) {
          return NULL;
        }
        *node = *arg->annotation;
        node->next = NULL;
        return node;
      }
    }
  }
  *node = *type;
  node->next = NULL;
  node->a = doc_substitute(type->a, args, depth + 1);
  node->b = doc_substitute(type->b, args, depth + 1);
  node->annotation = doc_substitute(type->annotation, args, depth + 1);
  node->items = NULL;
  Node *tail = NULL;
  for (Node *item = type->items; item; item = item->next) {
    Node *part = doc_substitute(item, args, depth + 1);
    if (!part) {
      return NULL;
    }
    parse_append(&node->items, &tail, part);
  }
  return node;
}

static Node *doc_instantiate(Node *alias, Node *arg) {
  Node *bindings = NULL;
  for (Node *param = alias->type_parameters; param; param = param->next) {
    Node *bound = source_node(param->source, N_TYPE_PARAMETER, param->start);
    bound->text = param->text;
    bound->annotation = arg ? arg : doc_substitute(param->a, bindings, 0);
    if (!bound->annotation) {
      return NULL;
    }
    bound->next = bindings;
    bindings = bound;
    if (arg) {
      arg = arg->next;
    }
  }
  return bindings ? doc_substitute(alias->annotation, bindings, 0) : alias->annotation;
}

static const char *doc_literal(Node *value);

static Node *doc_indexed_type(Parser *p, Node *type) {
  Node *object = type->a, *key = type->b;
  if (!object || !key || key->kind != N_TYPE_LITERAL || key->flags != TOK_STRING) {
    return NULL;
  }
  if (object->kind == N_TYPE_QUERY) {
    DocBinding *v = doc_binding(p, object->text);
    if (!v) {
      return NULL;
    }
    object = v->type ? v->type : v->value;
  }
  if (!object || (object->kind != N_OBJECT && object->kind != N_TYPE_OBJECT)) {
    return NULL;
  }
  for (Node *field = object->items; field; field = field->next) {
    if (field->text && !strcmp(field->text, key->text)) {
      if (field->annotation) {
        return field->annotation;
      }
      const char *primitive = doc_literal(field->a);
      if (!primitive) {
        return NULL;
      }
      Node *result = source_node(type->source, N_TYPE_NAME, type->start);
      result->text = primitive;
      return result;
    }
  }
  return NULL;
}

static Node *doc_resolve(Parser *p, Node *type) {
  for (unsigned depth = 0; type && depth < 64; depth++) {
    if (type->kind == N_TYPE_INDEX) {
      return doc_indexed_type(p, type);
    }
    if (type->kind != N_TYPE_NAME) {
      return type;
    }
    Node *alias = doc_alias(p, type->text);
    if (!alias) {
      return type;
    }
    type = doc_instantiate(alias, type->items);
  }
  return NULL;
}
