/* Inspect only leading documentation trivia identified by the lexer. Types
 * need not resolve to establish whether a parameter was explicitly typed. */
static const char *doc_space(const char *at, const char *end) {
  /* Asterisks decorate continuation lines, but on the same line they
   * can be a wildcard type or malformed text after a tag. */
  int continuation = 0;
  while (at < end && (isspace((unsigned char)*at) || (continuation && *at == '*'))) {
    continuation |= *at == '\r' || *at == '\n';
    at++;
  }
  return at;
}

static const char *doc_name(const char *at, const char *end) {
  while (at < end && (isalnum((unsigned char)*at) || *at == '_' || *at == '$')) {
    at++;
  }
  return at;
}

static const char *doc_close(const char *at, const char *end) {
  int depth = 1;
  char quote = 0;
  for (; at < end; at++) {
    if (quote) {
      if (*at == '\\' && at + 1 < end) {
        at++;
      } else if (*at == quote) {
        quote = 0;
      }
    } else if (*at == '\'' || *at == '"' || *at == '`') {
      quote = *at;
    } else if (*at == '{') {
      depth++;
    } else if (*at == '}' && !--depth) {
      break;
    }
  }
  return at;
}

static void jsdoc_declaration(Node *fn, size_t offset, int method) {
  if (!fn) {
    return;
  }
  Source *s = fn->source;
  /* A named function expression is scoped by a synthetic call. */
  if (fn->kind == N_CALL && fn->a && fn->a->kind == N_FUNCTION && fn->a->a &&
      fn->a->a->kind == N_BLOCK) {
    Node *vars = fn->a->a->items;
    if (vars && vars->kind == N_VARIABLES && vars->items && vars->items->text &&
        !strcmp(vars->items->text, "[[FunctionName]]")) {
      fn = vars->items->b;
    }
  }
  if (!fn || fn->kind != N_FUNCTION || (fn->flags & F_CLASS)) {
    return;
  }
  int receiver = method || (fn->flags & F_ARROW);
  int contextual = 0;
  const char *at = s->text + offset, *end = offset ? strstr(at, "*/") : NULL;
  while (end && at < end) {
    const char *tag = memchr(at, '@', end - at);
    if (!tag) {
      break;
    }
    at = tag + 1;
    if (tag != s->text + offset && !isspace((unsigned char)tag[-1]) && tag[-1] != '*') {
      continue;
    }
    const char *after = doc_name(at, end);
    const char *name = source_text(s->arena, at, after - at);
    at = doc_space(after, end);
    if (!strcmp(name, "callback")) {
      break;
    }
    int param =
        !strcmp(name, "param") || !strcmp(name, "arg") || !strcmp(name, "argument");
    /* The type may follow the parameter name instead. */
    const char *key = NULL;
    if (param && at < end && *at != '{') {
      key = at;
      at = doc_space(doc_name(at, end), end);
    }
    if (at == end || *at != '{') {
      continue;
    }
    const char *begin = at + 1, *close = doc_close(begin, end);
    if (close == end) {
      break;
    }
    at = doc_space(close + 1, end);
    if (doc_space(begin, close) == close) {
      continue;
    }
    if (!strcmp(name, "type") || !strcmp(name, "satisfies")) {
      contextual = 1;
    } else if (!strcmp(name, "this")) {
      receiver = 1;
    } else if (param) {
      if (!key) {
        key = at + (at < end && *at == '[');
      }
      const char *last = doc_name(key, end);
      if (key == last || (last < end && *last == '.')) {
        continue;
      }
      for (Node *p = fn->items; p; p = p->next) {
        if (p->a->kind == N_NAME && strlen(p->a->text) == (size_t)(last - key) &&
            !memcmp(key, p->a->text, last - key)) {
          p->flags |= F_JS_DOCUMENTED;
          break;
        }
      }
    }
  }
  if (!receiver && !contextual && s->arena->no_implicit_this) {
    fn->flags |= F_JS_IMPLICIT_THIS;
  }
  if (!contextual && s->arena->no_implicit_any) {
    for (Node *p = fn->items; p; p = p->next) {
      if (!p->annotation && !p->b && !(p->flags & F_JS_DOCUMENTED) &&
          p->a->kind == N_NAME && strcmp(p->a->text, "this")) {
        source_diagnostic(
            s, p->start,
            p->flags & F_REST
                ? "TS7019: Rest parameter '%s' implicitly has an 'any[]' type."
                : "TS7006: Parameter '%s' implicitly has an 'any' type.",
            p->a->text);
      }
    }
  }
}

/* Parse only the delimited type, with the TypeScript grammar. JSDoc also
 * permits syntax outside that grammar. Never let a speculative parse consume
 * program tokens or publish diagnostics against the temporary source. */
static Node *doc_type(Arena *arena, const char *begin, const char *end) {
  Source *s = source_alloc(arena, sizeof *s);
  /* Closure-style Object.<K, V> denotes the same dictionary as Object<K, V>.
   * Normalize only the opening generic delimiter, never string literals. */
  begin = doc_space(begin, end);
  char *text = source_text(arena, begin, end - begin);
  for (char *line = text; *line; line++) {
    if (*line == '\n' || *line == '\r') {
      while (line[1] == ' ' || line[1] == '\t') {
        line++;
      }
      if (line[1] == '*') {
        line[1] = ' ';
      }
    }
  }
  if (end - begin >= 8 && !memcmp(text, "Object.<", 8)) {
    text[6] = ' ';
  }
  *s =
      (Source){.path = "jsdoc.ts", .arena = arena, .length = end - begin, .text = text};
  Parser parser = {.lex.source = s};
  jmp_buf trial, *saved = arena->trial;
  int silent = arena->trial_silent;
  size_t count = arena->diagnostic_count;
  arena->trial = &trial;
  arena->trial_silent = 1;
  Node *type;
  if (setjmp(trial)) {
    type = NULL;
  } else {
    lex_next(&parser.lex);
    type = parse_type(&parser);
    if (parser.lex.token.kind != TOK_END || arena->diagnostic_count != count) {
      type = NULL;
    }
  }
  arena->trial = saved;
  arena->trial_silent = silent;
  if (arena->diagnostic_count != count) {
    source_discard_diagnostics(arena, count);
  }
  return type;
}

static Node *doc_tags(Parser *p, const char *start, const char *end, size_t *location) {
  Source *s = p->lex.source;
  Node *alias = NULL, *target = NULL;
  const char *at = start;
  while (at < end && (at = memchr(at, '@', end - at))) {
    const char *tag = at++;
    if (tag != start && tag[-1] != '*' && !isspace((unsigned char)tag[-1])) {
      continue;
    }
    const char *after = doc_name(at, end);
    const char *name = source_text(s->arena, at, after - at);
    at = doc_space(after, end);
    int define = !location && !strcmp(name, "typedef");
    if (define || !strcmp(name, "callback")) {
      alias = NULL;
    }
    int field = alias && (!strcmp(name, "property") || !strcmp(name, "prop"));
    if (at == end || *at != '{') {
      if (location && !strcmp(name, "satisfies")) {
        source_syntax_diagnostic(s, (at == end ? after : at) - s->text,
                                 "TS1005: '{' expected.");
      }
      continue;
    }
    const char *begin = at + 1, *close = doc_close(begin, end);
    if (close == end) {
      break;
    }
    at = doc_space(close + 1, end);
    if (location && !strcmp(name, "satisfies")) {
      *location = tag + 1 - s->text;
      target = doc_type(s->arena, begin, close);
    } else if (define || field) {
      int optional = field && at < end && *at == '[';
      if (optional) {
        at++;
      }
      const char *last = doc_name(at, end);
      if (last == at) {
        continue;
      }
      Node *item = source_node(s, N_PROPERTY, at - s->text);
      if (optional || (field && close > begin && close[-1] == '=')) {
        item->flags |= F_OPTIONAL;
      }
      item->text = source_text(s->arena, at, last - at);
      item->annotation = doc_type(s->arena, begin, close);
      if (define) {
        item->next = p->doc_types;
        p->doc_types = item;
        alias = item;
      } else {
        Node *type = alias->annotation;
        if (type && type->kind == N_TYPE_NAME && !type->items &&
            (!strcmp(type->text, "Object") || !strcmp(type->text, "object"))) {
          type->kind = N_TYPE_OBJECT;
        }
        if (type && type->kind == N_TYPE_OBJECT) {
          item->next = type->items;
          type->items = item;
        }
      }
    }
  }
  return target;
}

/* The lexer remembers the final comment for declaration tags. Earlier
 * typedef blocks in the same leading trivia are declarations too. */
static void doc_definitions(Parser *p) {
  Lexer *l = &p->lex;
  const char *at = l->source->text + l->previous_end;
  const char *end = l->source->text + l->token.start;
  while (at < end && (at = memchr(at, '/', end - at)) && at + 1 < end) {
    if (at[1] == '/') {
      while (at < end && *at != '\n' && *at != '\r') {
        at++;
      }
    } else if (at[1] == '*') {
      const char *close = strstr(at + 2, "*/");
      if (!close || close >= end) {
        break;
      }
      if (at + 2 < close && at[2] == '*') {
        doc_tags(p, at + 3, close, NULL);
      }
      at = close + 2;
    } else {
      at++;
    }
  }
}

static Node *doc_resolve(Parser *p, Node *type) {
  for (unsigned depth = 0; type && type->kind == N_TYPE_NAME && !type->items; depth++) {
    if (depth == 64) {
      return NULL;
    }
    Node *alias = p->doc_types;
    while (alias && strcmp(alias->text, type->text)) {
      alias = alias->next;
    }
    if (!alias) {
      break;
    }
    type = alias->annotation;
  }
  return type;
}

/* Reject a key only when every union arm is a known, different literal. */
static int doc_excludes(Parser *p, Node *keys, const char *key, unsigned *budget) {
  if (!*budget || !(keys = doc_resolve(p, keys))) {
    return 0;
  }
  --*budget;
  if (keys->kind == N_TYPE_UNION) {
    return doc_excludes(p, keys->a, key, budget) &&
           doc_excludes(p, keys->b, key, budget);
  }
  return keys->kind == N_TYPE_LITERAL &&
         (keys->flags == TOK_STRING || keys->flags == TOK_NUMBER) &&
         strcmp(keys->text, key);
}

static void doc_check_value(Parser *p, Node *value, Node *type, size_t location,
                            unsigned depth, int optional) {
  if (!value || depth == 64 || !(type = doc_resolve(p, type))) {
    return;
  }
  if (value->kind != N_OBJECT) {
    const char *actual = value->kind == N_NUMBER   ? "number"
                         : value->kind == N_BOOL   ? "boolean"
                         : value->kind == N_STRING ? "string"
                                                   : NULL;
    if (actual && type->kind == N_TYPE_NAME && !type->items &&
        (!strcmp(type->text, "number") || !strcmp(type->text, "string") ||
         !strcmp(type->text, "boolean")) &&
        strcmp(type->text, actual)) {
      source_diagnostic(value->source, location,
                        depth ? "TS2322: Type '%s' is not assignable to type '%s'."
                              : "TS1360: Type '%s' does not satisfy type '%s'.",
                        actual, type->text);
    }
    return;
  }
  Node *keys = NULL;
  if (type->kind == N_TYPE_NAME && type->items) {
    if (!strcmp(type->text, "Partial") || !strcmp(type->text, "Readonly") ||
        !strcmp(type->text, "Required")) {
      if (!optional && strcmp(type->text, "Readonly")) {
        optional = !strcmp(type->text, "Partial") ? 1 : -1;
      }
      doc_check_value(p, value, type->items, location, depth + 1, optional);
      return;
    }
    if ((!strcmp(type->text, "Record") || !strcmp(type->text, "Object")) &&
        type->items->next) {
      keys = type->items;
    }
  }
  if (!keys && (type->kind != N_TYPE_OBJECT || !type->items)) {
    return;
  }
  size_t previous = value->source->arena->diagnostic_count;
  int complete = !keys && optional != 1;
  for (Node *prop = value->items; prop; prop = prop->next) {
    char number[48];
    size_t length;
    const char *key = literal_key(prop, number, &length);
    if (!key || strlen(key) != length) {
      complete = 0;
      continue;
    }
    Node *member = type->items;
    if (keys) {
      unsigned budget = 256;
      if (!doc_excludes(p, keys, key, &budget)) {
        doc_check_value(p, prop->a, keys->next, prop->name_start, depth + 1, 0);
        continue;
      }
    } else {
      while (member && strcmp(member->text, key)) {
        if (!strcmp(member->text, "[]") || member->flags & F_MAPPED) {
          return;
        }
        member = member->next;
      }
      if (member) {
        doc_check_value(p, prop->a, member->annotation, prop->name_start, depth + 1, 0);
        continue;
      }
    }
    if (value->source->arena->diagnostic_count != previous) {
      return;
    }
    source_diagnostic(value->source, prop->name_start,
                      "TS2353: Unknown property '%s' in object literal.", key);
    return;
  }
  /* A spread or dynamic key could supply any absent member. */
  if (!complete || value->source->arena->diagnostic_count != previous) {
    return;
  }
  int missing = 0;
  const char *name = NULL;
  for (Node *field = type->items; field; field = field->next) {
    if ((field->flags & F_MAPPED) || !strcmp(field->text, "[]") ||
        (!optional && (field->flags & F_OPTIONAL))) {
      continue;
    }
    Node *prop = value->items;
    char number[48];
    size_t length;
    while (prop && strcmp(literal_key(prop, number, &length), field->text)) {
      prop = prop->next;
    }
    if (!prop) {
      missing++;
      name = field->text;
    }
  }
  if (missing == 1) {
    source_diagnostic(value->source, location,
                      "TS2741: Property '%s' is missing in object literal.", name);
  } else if (missing > 1) {
    source_diagnostic(value->source, location,
                      "TS%d: Object literal is missing %d required properties.",
                      missing > 5 ? 2740 : 2739, missing);
  }
}

static void doc_satisfies(Parser *p, Node *value, size_t offset) {
  if (offset && value) {
    const char *start = value->source->text + offset;
    const char *end = strstr(start, "*/");
    if (end) {
      size_t location = 0;
      Node *target = doc_tags(p, start, end, &location);
      doc_check_value(p, value, target, location, 0, 0);
    }
  }
}
