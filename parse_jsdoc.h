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

/* Neither the Function type nor its JSDoc spelling provides a contextual
 * signature. A parenthesized parameter list after the name is trailing text. */
static int doc_unspecified_signature(const char *first, const char *end) {
  const char *last = doc_name(first, end);
  const char *after = doc_space(last, end);
  if (first < end && *first == '?' && doc_space(first + 1, end) == end) {
    return 1;
  }
  return last - first == 8 &&
         (!memcmp(first, "function", 8) || !memcmp(first, "Function", 8)) &&
         (after == end || *after == '(');
}

/* The TypeScript grammar accepts conditional types, whereas the JSDoc
 * postfix nullable marker can only end a type (before an optional '='). */
static const char *doc_type_error(const char *begin, const char *end) {
  const char *first = doc_space(begin, end);
  if (end - first >= 3 && !memcmp(first, "...", 3)) {
    first = doc_space(first + 3, end);
  }
  while (first < end && (*first == '!' || *first == '?')) {
    first = doc_space(first + 1, end);
  }
  if (first == end) {
    return end;
  }
  const char *name_end = doc_name(first, end);
  const char *after = doc_space(name_end, end);
  if (after < end && *after == '(' && doc_unspecified_signature(first, end)) {
    return after;
  }
  if (name_end > first && after < end && (*after == '~' || *after == ':')) {
    return after;
  }
  if (name_end > first && after < end && *after == '?') {
    const char *next = doc_space(after + 1, end);
    if (next < end && *next != '=') {
      return after;
    }
  }
  return NULL;
}

/* Parameter names may precede the type and may be enclosed in backticks. */
static const char *doc_param_name(const char *at, const char *end) {
  if (at < end && *at == '[') {
    at = doc_space(at + 1, end);
  }
  return at + (at < end && *at == '`');
}

static const char *doc_param_type(const char *at, const char *end) {
  const char *last = doc_name(doc_param_name(at, end), end);
  if (last < end && *last == '`') {
    last++;
  }
  if (last < end && *last == ']') {
    last++;
  }
  return doc_space(last, end);
}

static int doc_array_parameter(const char *begin, const char *end) {
  const char *first = doc_space(begin, end);
  while (end > first && isspace((unsigned char)end[-1])) {
    end--;
  }
  return (end - first >= 3 && !memcmp(first, "...", 3)) ||
         (end - first >= 2 && !memcmp(end - 2, "[]", 2)) ||
         (end - first >= 6 && !memcmp(first, "Array<", 6));
}

static int doc_reads_arguments(Node *n, unsigned depth) {
  if (!n || depth > 128 || n->kind == N_FUNCTION) {
    return 0;
  }
  if (n->kind == N_NAME) {
    return !strcmp(n->text, "arguments");
  }
  for (Node *item = n->items; item; item = item->next) {
    if (doc_reads_arguments(item, depth + 1)) {
      return 1;
    }
  }
  return doc_reads_arguments(n->a, depth + 1) || doc_reads_arguments(n->b, depth + 1) ||
         doc_reads_arguments(n->c, depth + 1);
}

/* In an unannotated binding pattern a default can provide the element
 * type. An empty array still has no element type from which to infer. */
static void doc_pattern(Node *pattern, Node *initial) {
  for (Node *part = pattern->items; part; part = part->next) {
    if (!part->a || (part->flags & F_REST)) {
      continue;
    }
    if (part->a->kind != N_NAME) {
      doc_pattern(part->a, part->b ? part->b : initial);
    } else if ((!initial && !part->b) ||
               (part->b && part->b->kind == N_ARRAY && !part->b->items)) {
      source_diagnostic(part->source, part->a->start,
                        "TS7031: Binding element '%s' implicitly has an 'any' type.",
                        part->a->text);
    }
  }
}

enum { DOC_SETTER = 2 };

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
  Node *optional = NULL, *position = fn->items;
  int arguments = -1;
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
    if (!strcmp(name, "this") && (at == end || *at == '@')) {
      source_diagnostic(s, after - s->text, "TS1110: Type expected.");
    }
    if (param && at < end && *at != '{') {
      key = at;
      at = doc_param_type(at, end);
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
    if (param || !strcmp(name, "returns") || !strcmp(name, "return") ||
        !strcmp(name, "this")) {
      const char *error = doc_type_error(begin, close);
      if (error) {
        source_diagnostic(s, error - s->text,
                          error == close ? "TS1110: Type expected."
                                         : "TS1005: '}' expected.");
      }
    }
    if (!strcmp(name, "type") || !strcmp(name, "satisfies")) {
      /* A primitive annotation cannot supply parameter types. */
      const char *first = doc_space(begin, close);
      const char *last = doc_name(first, close);
      const char *type = source_text(s->arena, first, last - first);
      if (!doc_unspecified_signature(first, close) &&
          (doc_space(last, close) != close ||
           (strcmp(type, "number") && strcmp(type, "string") &&
            strcmp(type, "boolean")))) {
        contextual = 1;
      }
    } else if (!strcmp(name, "this")) {
      receiver = 1;
    } else if (param) {
      const char *raw = key ? key : at;
      key = doc_param_name(raw, end);
      const char *last = doc_name(key, end);
      if (key == last || (last < end && (*last == '.' || *last == '['))) {
        continue;
      }
      /* A pattern has no formal name. Its tag is matched by position,
       * excluding qualified tags for individual object properties. */
      Node *formal = position;
      if (position) {
        position = position->next;
      }
      if (!formal || formal->a->kind == N_NAME) {
        for (formal = fn->items; formal; formal = formal->next) {
          if (formal->a->kind == N_NAME &&
              strlen(formal->a->text) == (size_t)(last - key) &&
              !memcmp(formal->a->text, key, last - key)) {
            break;
          }
        }
      }
      if (!formal) {
        if (arguments < 0) {
          arguments = !(fn->flags & F_ARROW) && doc_reads_arguments(fn->a, 0);
        }
        if (!arguments || !doc_array_parameter(begin, close)) {
          source_diagnostic(
              s, key - s->text,
              arguments ? "TS8029: JSDoc parameter has no matching parameter. Use an "
                          "array type for arguments."
                        : "TS8024: JSDoc parameter has no matching parameter.");
        }
        continue;
      }
      formal->flags |= F_JS_DOCUMENTED;
      const char *finish = close;
      while (finish > begin && isspace((unsigned char)finish[-1])) {
        finish--;
      }
      int opt = *raw == '[' || (finish > begin && finish[-1] == '=');
      if (opt && method == DOC_SETTER) {
        source_diagnostic(
            s, tag - s->text,
            "TS1051: A 'set' accessor cannot have an optional parameter.");
      }
      if (formal->flags & F_REST) {
        const char *first = doc_space(begin, close);
        if (opt) {
          source_diagnostic(s, tag - s->text,
                            "TS1047: A rest parameter cannot be optional.");
        }
        if (opt ||
            (finish - first == 6 &&
             (!memcmp(first, "string", 6) || !memcmp(first, "number", 6))) ||
            (finish - first == 7 && !memcmp(first, "boolean", 7))) {
          source_diagnostic(s, formal->start,
                            "TS2370: A rest parameter must be of an array type.");
        }
      } else if (opt) {
        if (formal->a->kind != N_NAME && !formal->b) {
          source_diagnostic(s, formal->a->start,
                            "TS2463: A binding pattern parameter cannot be optional in "
                            "an implementation signature.");
          if (s->arena->strict_null_checks && formal->a->kind == N_ARRAY &&
              doc_array_parameter(begin,
                                  finish - (finish > begin && finish[-1] == '='))) {
            source_diagnostic(s, formal->a->start,
                              "TS2488: An optional array must have an initializer "
                              "before destructuring.");
          }
        }
        Node *entry = source_node(s, N_PARAM, formal->start);
        entry->a = formal;
        entry->next = optional;
        optional = entry;
      }
    }
  }
  int seen_optional = 0;
  for (Node *formal = fn->items; optional && formal; formal = formal->next) {
    Node *entry = optional;
    while (entry && entry->a != formal) {
      entry = entry->next;
    }
    if (entry) {
      seen_optional = 1;
    } else if (seen_optional && !formal->b && !(formal->flags & F_REST)) {
      source_diagnostic(
          s, formal->start,
          "TS1016: A required parameter cannot follow an optional parameter.");
      break;
    }
  }
  if (!receiver && !contextual && s->arena->no_implicit_this) {
    fn->flags |= F_JS_IMPLICIT_THIS;
  }
  if (method != DOC_SETTER && !contextual && s->arena->no_implicit_any) {
    for (Node *p = fn->items; p; p = p->next) {
      if (!p->annotation && !(p->flags & F_JS_DOCUMENTED) && p->a->kind != N_NAME) {
        doc_pattern(p->a, p->b);
      }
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

/* Record names separately from the executable AST. The module scope is
 * complete only after binding, and the type parser used a temporary source. */
static void doc_references(Source *source, Node *type, size_t offset, unsigned depth) {
  if (!type || depth >= 64 || type->kind == N_TYPE_QUERY ||
      type->kind == N_TYPE_LITERAL || type->type_parameters) {
    return;
  }
  if (type->kind == N_TYPE_NAME && type->text &&
      !typescript_predefined_type(type->text) && type->text[0] != '[' &&
      !(type->flags & F_TYPE_ONLY)) {
    Node *ref = source_node(source, N_TYPE_NAME, offset + type->start);
    ref->text = type->text;
    ref->items = type->items;
    ref->name_start = offset;
    ref->next = source->jsdoc_references;
    source->jsdoc_references = ref;
  }
  if (type->kind == N_TYPE_FUNCTION || type->kind == N_TYPE_ARRAY ||
      type->kind == N_TYPE_TUPLE_ITEM || type->kind == N_TYPE_INTERSECTION ||
      type->kind == N_TYPE_UNION) {
    doc_references(source, type->a, offset, depth + 1);
    doc_references(source, type->b, offset, depth + 1);
  }
  if (type->kind == N_TYPE_OBJECT || type->kind == N_TYPE_FUNCTION ||
      type->kind == N_TYPE_TUPLE || type->kind == N_TYPE_NAME) {
    for (Node *item = type->items; item; item = item->next) {
      if (item->flags & F_MAPPED) {
        continue;
      }
      doc_references(source, item->annotation ? item->annotation : item, offset,
                     depth + 1);
    }
  }
}

/* Parse only the delimited type, with the TypeScript grammar. JSDoc also
 * permits syntax outside that grammar. Never let a speculative parse consume
 * program tokens or publish diagnostics against the temporary source. */
static Node *doc_type(Source *origin, const char *begin, const char *end) {
  Arena *arena = origin->arena;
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
  doc_references(origin, type, begin - origin->text, 0);
  /* Qualify the type parser's synthetic bindings against the original file.
   * A typeof query binds the namespace and selects the member afterwards. */
  for (Node *request = type ? parser.synthetic_imports : NULL; request;) {
    Node *next = request->next;
    Lexer l = {.source = s, .at = request->start};
    lex_next(&l);
    token_take(&l, "typeof");
    if (token_take(&l, "import") && token_take(&l, "(") && l.token.kind == TOK_STRING) {
      lex_next(&l);
      if (token_take(&l, ")") && token_take(&l, ".") && l.token.kind == TOK_NAME) {
        Node *binding = request->items;
        binding->text = l.token.text;
        binding->start = begin - origin->text + l.token.start;
        request->start += begin - origin->text;
        binding->source = request->source = origin;
        request->next = origin->jsdoc_imports;
        origin->jsdoc_imports = request;
      }
    }
    request = next;
  }
  return type;
}

#include "parse_jsdoc_types.h"

typedef struct {
  size_t satisfies_at, type_at, binding_at;
  int initializer, unspecified_signature, wildcard;
  Node *type, *returns, *params, *templates;
} DocAnnotation;

static Node *doc_union_name(Source *s, Node *type, const char *name) {
  if (!type) {
    return NULL;
  }
  Node *either = source_node(s, N_TYPE_UNION, 0);
  either->a = type;
  either->b = source_node(s, N_TYPE_NAME, 0);
  either->b->text = name;
  return either;
}

/* Optionality affects arity independently of the parameter's value type. */
static void doc_parameter(Node *param, const char *begin, const char *end,
                          int bracketed) {
  Source *s = param->source;
  begin = doc_space(begin, end);
  while (end > begin && isspace((unsigned char)end[-1])) {
    end--;
  }
  if (end > begin && end[-1] == '=') {
    bracketed = 1;
    end--;
  }
  int nullable = 0;
  while (begin < end && (*begin == '?' || *begin == '!')) {
    nullable |= *begin == '?';
    begin = doc_space(begin + 1, end);
  }
  while (end > begin && (end[-1] == '?' || end[-1] == '!')) {
    nullable |= end[-1] == '?';
    end--;
  }
  Node *type = doc_type(s, begin, end);
  if (nullable) {
    type = doc_union_name(s, type, "null");
  }
  if (bracketed) {
    param->flags |= F_OPTIONAL;
    type = doc_union_name(s, type, "undefined");
  }
  param->annotation = type;
}

/* A leading star on a continuation line is trivia. A second star is
 * the wildcard type. Preserve offsets into the original comment when
 * reporting a missing member type after the speculative parse fails. */
static void doc_missing_member_type(Source *s, const char *begin, const char *end) {
  char quote = 0;
  for (const char *at = begin; at < end; at++) {
    if (quote) {
      if (*at == '\\' && at + 1 < end) {
        at++;
      } else if (*at == quote) {
        quote = 0;
      }
    } else if (*at == '\'' || *at == '"' || *at == '`') {
      quote = *at;
    } else if (*at == ':') {
      const char *next = at + 1;
      int line = 0;
      while (next < end) {
        if (*next == '\n' || *next == '\r') {
          line = 1;
        } else if (line && *next == '*') {
          line = 0;
        } else if (!isspace((unsigned char)*next)) {
          break;
        }
        next++;
      }
      if (next < end && (*next == ',' || *next == ';' || *next == '}')) {
        source_diagnostic(s, next - s->text, "TS1110: Type expected.");
      }
    }
  }
}

/* Reuse the TypeScript import grammar, including renamed, default and
 * namespace bindings. Decorations on continuation lines occupy one byte
 * so the loader can still diagnose the original binding location. */
static Node *import(Parser *p);

static void doc_import(Parser *p, const char *tag, const char *begin, const char *end) {
  Source *origin = p->lex.source;
  Arena *arena = origin->arena;
  const char prefix[] = "import type ";
  size_t skip = sizeof prefix - 1;
  size_t length = skip + (end - begin);
  char *text = source_alloc(arena, length + 1);
  memcpy(text, prefix, skip);
  memcpy(text + skip, begin, end - begin);
  for (char *line = text + skip; *line; line++) {
    if (*line == '\n' || *line == '\r') {
      while (line[1] == ' ' || line[1] == '\t') {
        line++;
      }
      if (line[1] == '*') {
        line[1] = ' ';
      }
    }
  }
  Source source = {.path = "jsdoc.ts", .arena = arena, .length = length, .text = text};
  Parser parser = {.lex.source = &source};
  jmp_buf trial, *saved = arena->trial;
  int silent = arena->trial_silent;
  size_t count = arena->diagnostic_count;
  arena->trial = &trial;
  arena->trial_silent = 1;
  Node *request;
  size_t unexpected = 0, attribute = 0, path_start = 0;
  size_t expression = 0;
  int missing = 0, missing_from = 0;
  if (setjmp(trial)) {
    request = NULL;
    unexpected = attribute = expression = 0;
  } else {
    /* JSDoc uses an import clause, never an import-equals declaration.
     * Preserve the module request even when its attributes are invalid. */
    Lexer look = {.source = &source};
    lex_next(&look);
    lex_next(&look);
    lex_next(&look);
    /* An absent expression is reported at the previous token's end, before
     * trailing whitespace. A missing 'from' points at the next token. */
    if (look.token.kind == TOK_END) {
      expression = skip;
    } else if (look.token.kind == TOK_NAME) {
      lex_next(&look);
      if (look.token.kind == TOK_END) {
        expression = look.previous_end;
        missing_from = 1;
      } else if (token_is(&look, "=") || token_is(&look, "*")) {
        unexpected = look.token.start;
      }
    }
    while (look.token.kind != TOK_END && !unexpected) {
      if (!token_take(&look, "from")) {
        lex_next(&look);
        continue;
      }
      if (look.token.kind == TOK_END) {
        expression = look.previous_end;
        break;
      }
      if (look.token.kind != TOK_STRING) {
        continue;
      }
      path_start = look.token.start;
      lex_next(&look);
      if (token_is(&look, "with")) {
        size_t pos = look.token.start;
        lex_next(&look);
        missing = !token_take(&look, "{");
        if (missing || look.token.kind != TOK_STRING ||
            strcmp(look.token.text, "resolution-mode")) {
          attribute = pos;
          text[pos] = 0;
          source.length = pos;
        }
      }
      break;
    }
    lex_next(&parser.lex);
    request = unexpected || expression ? NULL : import(&parser);
    if (request && path_start) {
      request->start = path_start;
    }
  }
  arena->trial = saved;
  arena->trial_silent = silent;
  if (arena->diagnostic_count != count) {
    source_discard_diagnostics(arena, count);
  }
  if (expression) {
    source_diagnostic(origin, begin - origin->text + (expression - skip),
                      "TS1109: Expression expected.");
    if (missing_from) {
      source_diagnostic(origin, end - origin->text, "TS1005: 'from' expected.");
    }
  }
  if (unexpected) {
    size_t at = begin - origin->text + (unexpected - skip);
    source_diagnostic(origin, at, "TS1005: 'from' expected.");
    source_diagnostic(origin, at, "TS1141: String literal expected.");
  }
  if (attribute) {
    size_t at = begin - origin->text + (attribute - skip);
    if (missing) {
      source_diagnostic(origin, at, "TS1464: Expected one resolution-mode attribute.");
    }
    source_diagnostic(
        origin, at,
        "TS2857: Import attributes cannot be used with type-only imports or exports.");
    if (missing) {
      source_diagnostic(origin, end - origin->text, "TS1005: '{' expected.");
    }
  }
  if (!request || request->kind != N_IMPORT || !request->text || !request->items) {
    return;
  }
  request->source = origin;
  request->start = request->start >= skip
                       ? begin - origin->text + (request->start - skip)
                       : (size_t)(tag - origin->text);
  for (Node *b = request->items; b; b = b->next) {
    Node *parts[] = {b, b->a, b->b};
    for (size_t i = 0; i < 3; i++) {
      if (parts[i]) {
        parts[i]->source = origin;
        parts[i]->start = begin - origin->text + (parts[i]->start - skip);
      }
    }
  }
  request->next = p->synthetic_imports;
  p->synthetic_imports = request;
}

static const char *doc_qualified_name(const char *at, const char *end) {
  const char *last = doc_name(at, end);
  while (last < end && *last == '.' && doc_name(last + 1, end) > last + 1) {
    last = doc_name(last + 1, end);
  }
  return last;
}

static Node *doc_define_alias(Parser *p, const char *key, const char *last, Node *type,
                              Node *params) {
  Source *s = p->lex.source;
  Node *alias = source_node(s, N_PROPERTY, key - s->text);
  alias->text = source_text(s->arena, key, last - key);
  alias->annotation = type;
  alias->type_parameters = params;
  alias->next = p->doc_types;
  p->doc_types = alias;
  if (p->statement_depth <= 1 && !p->function_depth) {
    s->jsdoc_types = alias;
  }
  return alias;
}

static Node *doc_tags(Parser *p, const char *start, const char *end,
                      DocAnnotation *doc) {
  Source *s = p->lex.source;
  Node *alias = NULL, *target = NULL, *params = NULL, *tail = NULL;
  int nested = 0, explicit_type = 0, in_typedef = 0, callback = 0;
  Node *prior = s->jsdoc_references;
  Node *decl_params = NULL;
  const char *at = start;
  while (at < end && (at = memchr(at, '@', end - at))) {
    const char *tag = at++;
    if (tag != start && tag[-1] != '*' && !isspace((unsigned char)tag[-1])) {
      continue;
    }
    const char *after = doc_name(at, end);
    const char *name = source_text(s->arena, at, after - at);
    at = doc_space(after, end);
    if (!doc && !strcmp(name, "import")) {
      doc_import(p, tag, after, end);
      continue;
    }
    if (doc && !strcmp(name, "typedef")) {
      in_typedef = 1;
    }
    if (doc && in_typedef && !strcmp(name, "type")) {
      continue;
    }
    if (doc && !strcmp(name, "callback")) {
      break;
    }
    if (doc && !strcmp(name, "template")) {
      at = doc_template(s, at, end, &params, &tail);
      continue;
    }
    if (!doc && !strcmp(name, "template")) {
      if (nested) {
        source_diagnostic(s, tag + 1 - s->text,
                          "TS8039: A JSDoc '@template' tag may not follow a "
                          "'@typedef', '@callback', or '@overload' tag.");
      }
      if (at < end && *at == '{') {
        const char *close = doc_close(at + 1, end);
        if (close < end) {
          const char *key = doc_space(close + 1, end);
          if (key == end || *key == '@') {
            source_diagnostic(
                s, close + 1 - s->text,
                "TS1069: Unexpected token. A type parameter name was expected.");
          }
        }
      }
      at = doc_template(s, at, end, &params, &tail);
      continue;
    }
    if (doc && !strcmp(name, "type") && at < end && *at != '{') {
      const char *last = doc_name(at, end);
      if (last > at) {
        doc->type_at = at - s->text;
        doc->type = doc_type(s, at, last);
        at = last;
      }
      continue;
    }
    int parameter_tag = doc && (!strcmp(name, "param") || !strcmp(name, "arg") ||
                                !strcmp(name, "argument"));
    const char *before = NULL;
    if (parameter_tag && at < end && *at != '{') {
      before = at;
      at = doc_param_type(at, end);
    }
    int define = !doc && !strcmp(name, "typedef");
    if (!doc && (define || !strcmp(name, "callback") || !strcmp(name, "overload"))) {
      alias = NULL;
      explicit_type = 0;
      nested = !define;
      callback = !strcmp(name, "callback");
      if (callback && doc_name(at, end) > at) {
        alias = doc_define_alias(p, at, doc_qualified_name(at, end), NULL, params);
        decl_params = params;
        params = tail = NULL;
      }
    }
    int field = alias && (!strcmp(name, "property") || !strcmp(name, "prop"));
    if (at == end || *at != '{') {
      if (define && at < end && doc_name(at, end) > at) {
        const char *last = doc_qualified_name(at, end);
        decl_params = params;
        alias = doc_define_alias(p, at, last, NULL, params);
        params = tail = NULL;
        nested = 1;
        at = last;
      } else if (!doc && !strcmp(name, "implements") && (at == end || *at == '@')) {
        source_diagnostic(s, after - s->text, "TS1003: Identifier expected.");
      }
      if (doc && !strcmp(name, "satisfies")) {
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
    if (callback && (!strcmp(name, "param") || !strcmp(name, "returns") ||
                     !strcmp(name, "return"))) {
      Node *part = doc_type(s, begin, close);
      if (alias && part && strcmp(name, "param")) {
        alias->annotation = source_node(s, N_TYPE_FUNCTION, alias->start);
        alias->annotation->a = part;
      }
    } else if (alias && !strcmp(name, "type")) {
      if (explicit_type) {
        source_diagnostic(
            s, close + 1 - s->text,
            "TS8033: A JSDoc '@typedef' tag may not contain multiple '@type' tags.");
      } else {
        alias->annotation = doc_type(s, begin, close);
      }
      explicit_type = 1;
    } else if (doc && !strcmp(name, "satisfies")) {
      doc->satisfies_at = tag + 1 - s->text;
      target = doc_type(s, begin, close);
    } else if (doc && !strcmp(name, "type")) {
      const char *first = doc_space(begin, close);
      doc->type_at = first - s->text;
      doc->wildcard =
          first < close && *first == '*' && doc_space(first + 1, close) == close;
      doc->unspecified_signature = doc_unspecified_signature(first, close);
      if (doc->unspecified_signature) {
        const char *after = doc_space(doc_name(first, close), close);
        if (*first == '?') {
          source_diagnostic(s, close - s->text, "TS1110: Type expected.");
        } else if (after < close) {
          source_diagnostic(s, after - s->text, "TS1005: '}' expected.");
        }
      }
      doc->type = doc_type(s, begin, close);
    } else if (doc && (!strcmp(name, "return") || !strcmp(name, "returns"))) {
      doc->returns = doc_type(s, begin, close - (close > begin && close[-1] == '='));
    } else if (parameter_tag) {
      const char *raw = before ? before : at;
      const char *key = doc_param_name(raw, end);
      const char *last = doc_name(key, end), *parent = NULL;
      while (last < end && *last == '.') {
        parent = last;
        last = doc_name(last + 1, end);
      }
      if (key == last) {
        continue;
      }
      if (parent) {
        Node *outer = doc->params;
        while (outer && (strlen(outer->text) != (size_t)(parent - key) ||
                         memcmp(outer->text, key, parent - key))) {
          outer = outer->next;
        }
        if (!outer || (outer->annotation && outer->annotation->kind == N_TYPE_NAME &&
                       strcmp(outer->annotation->text, "object") &&
                       strcmp(outer->annotation->text, "Object"))) {
          source_diagnostic(s, key - s->text,
                            "TS8032: Qualified parameter name requires an enclosing "
                            "object parameter.");
        }
      }
      Node *param = source_node(s, N_PARAM, key - s->text);
      param->text = source_text(s->arena, key, last - key);
      doc_parameter(param, begin, close, *raw == '[');
      param->next = doc->params;
      doc->params = param;
    } else if (define || field) {
      int optional = field && at < end && *at == '[';
      if (optional) {
        at++;
      }
      const char *last = define ? doc_qualified_name(at, end) : doc_name(at, end);
      const char *error = doc_type_error(begin, close);
      if (error && error < close) {
        if (define) {
          source_diagnostic(s, error - 1 - s->text, "TS1003: Identifier expected.");
        }
        source_diagnostic(s, error - s->text, "TS1005: '}' expected.");
        continue;
      }
      if (last == at) {
        const char *missing = at == end ? close + 1 : at;
        if (define) {
          source_diagnostic(s, missing - 1 - s->text, "TS1003: Identifier expected.");
        }
        source_diagnostic(s, missing - s->text, "TS1003: Identifier expected.");
        continue;
      }
      if (define) {
        Node *type = doc_type(s, begin, close);
        if (!type && doc_space(begin, close) < close &&
            *doc_space(begin, close) == '{') {
          doc_missing_member_type(s, begin, close);
        }
        decl_params = params;
        alias = doc_define_alias(p, at, last, type, params);
        params = tail = NULL;
        nested = type && type->kind == N_TYPE_NAME &&
                 (!strcmp(type->text, "Object") || !strcmp(type->text, "object"));
      } else {
        Node *item = source_node(s, N_PROPERTY, at - s->text);
        int equals = close > begin && close[-1] == '=';
        if (optional || equals) {
          item->flags |= F_OPTIONAL;
        }
        item->text = source_text(s->arena, at, last - at);
        item->annotation = doc_type(s, begin, close - equals);
        if (!alias->annotation) {
          alias->annotation = source_node(s, N_TYPE_OBJECT, alias->start);
        }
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
  for (Node *ref = s->jsdoc_references; ref && ref != prior; ref = ref->next) {
    for (Node *local = p->local_classes; local; local = local->next) {
      if (local->a && !strcmp(local->text, ref->text)) {
        ref->a = local;
        break;
      }
    }
    if (!ref->a) {
      ref->a = p->doc_types;
    }
    ref->type_parameters = decl_params ? decl_params : params;
  }
  if (doc) {
    doc->templates = params;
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

static const char *doc_primitive(Node *type) {
  if (!type || type->kind != N_TYPE_NAME || type->items) {
    return NULL;
  }
  if (!strcmp(type->text, "String") || !strcmp(type->text, "string")) {
    return "string";
  }
  if (!strcmp(type->text, "Boolean") || !strcmp(type->text, "boolean")) {
    return "boolean";
  }
  if (!strcmp(type->text, "Number") || !strcmp(type->text, "number")) {
    return "number";
  }
  if (!strcmp(type->text, "undefined") || !strcmp(type->text, "null")) {
    return type->text;
  }
  return NULL;
}

static int doc_incompatible(Parser *p, Node *value, Node *type, const char *actual,
                            unsigned *budget) {
  if (!p->lex.source->arena->strict_null_checks &&
      (!strcmp(actual, "null") || !strcmp(actual, "undefined"))) {
    return 0;
  }
  if (!*budget || !(type = doc_resolve(p, type))) {
    return 0;
  }
  --*budget;
  if (type->kind == N_TYPE_UNION) {
    return doc_incompatible(p, value, type->a, actual, budget) &&
           doc_incompatible(p, value, type->b, actual, budget);
  }
  if (type->kind == N_TYPE_LITERAL) {
    if (type->flags == TOK_NUMBER) {
      return value->kind != N_NUMBER || value->number != type->number;
    }
    if (type->flags == TOK_STRING) {
      return value->kind != N_STRING || strcmp(value->text, type->text);
    }
    if (value->kind == N_BOOL) {
      return strcmp(type->text, value->number ? "true" : "false");
    }
  }
  const char *expected = doc_primitive(type);
  return expected && strcmp(actual, expected);
}

static void doc_assignment(Parser *p, Node *value, Node *type, const char *actual,
                           size_t location, int satisfies) {
  unsigned budget = 256;
  if (actual && doc_incompatible(p, value, type, actual, &budget)) {
    source_diagnostic(
        value->source, location,
        satisfies ? "TS1360: Type '%s' does not satisfy the documented type."
                  : "TS2322: Type '%s' is not assignable to the documented type.",
        actual);
  }
}

static const char *doc_literal(Node *value) {
  if (!value) {
    return NULL;
  }
  if (value->kind == N_NULL) {
    return "null";
  }
  return value->kind == N_NUMBER   ? "number"
         : value->kind == N_BOOL   ? "boolean"
         : value->kind == N_STRING ? "string"
                                   : NULL;
}

static const char *doc_argument_type(Parser *p, Node *value) {
  if (value->kind == N_NAME && !strcmp(value->text, "undefined") &&
      !doc_binding(p, value->text)) {
    return "undefined";
  }
  return doc_literal(value);
}

static void doc_check_value(Parser *p, Node *value, Node *type, size_t location,
                            unsigned depth, int optional) {
  if (!value || depth == 64 || !(type = doc_resolve(p, type))) {
    return;
  }
  for (Node *cast = p->doc_assertions; cast; cast = cast->next) {
    if (cast->a == value) {
      return;
    }
  }
  if (value->kind == N_ARRAY) {
    Node *entry = type->kind == N_TYPE_TUPLE ? type->items : NULL;
    if (type->kind == N_TYPE_NAME && !strcmp(type->text, "Parameters") && type->items &&
        type->items->kind == N_TYPE_QUERY) {
      DocBinding *fn = doc_binding(p, type->items->text);
      if (fn && fn->type && fn->type->kind == N_TYPE_FUNCTION) {
        entry = fn->type->items;
      }
    }
    for (Node *item = value->items; item; item = item->next) {
      Node *expected = type->kind == N_TYPE_ARRAY ? type->a : entry;
      if (!expected || item->flags & F_SPREAD) {
        break;
      }
      if (expected->kind == N_PARAM) {
        expected = expected->annotation;
      }
      if (expected && expected->kind == N_TYPE_TUPLE_ITEM) {
        expected = expected->a;
      }
      doc_check_value(p, item, expected, item->start, depth + 1, 0);
      if (entry) {
        entry = entry->next;
      }
    }
    return;
  }
  if (value->kind != N_OBJECT) {
    doc_assignment(p, value, type, doc_argument_type(p, value), location, !depth);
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

static Node *doc_param_tag(Node *tags, Node *name) {
  for (Node *tag = tags; name && name->kind == N_NAME && tag; tag = tag->next) {
    if (!strcmp(tag->text, name->text)) {
      return tag;
    }
  }
  return NULL;
}

static void doc_call(Parser *p, Node *call) {
  DocBinding *binding = doc_binding(p, call->a->text);
  if (!binding || !binding->params || !binding->value ||
      binding->value->kind != N_FUNCTION) {
    return;
  }
  Node *arg = call->items;
  Node *bad = NULL;
  for (Node *formal = binding->value->items; formal; formal = formal->next) {
    if ((formal->flags & F_REST) || (arg && (arg->flags & F_SPREAD))) {
      return;
    }
    Node *tag = doc_param_tag(binding->params, formal->a);
    if (!arg) {
      if (tag && !(tag->flags & F_OPTIONAL) && !formal->b) {
        source_diagnostic(call->source, call->start,
                          "TS2554: Expected an argument for '%s'.", tag->text);
        return;
      }
      continue;
    }
    const char *actual = doc_argument_type(p, arg);
    unsigned budget = 256;
    if (!bad && tag && actual && !(formal->b && !strcmp(actual, "undefined")) &&
        doc_incompatible(p, arg, tag->annotation, actual, &budget)) {
      bad = arg;
    }
    arg = arg->next;
  }
  if (bad) {
    source_diagnostic(
        call->source, bad->start,
        "TS2345: Argument is not assignable to the documented parameter type.");
  }
}

/* Parameter writes and returns belong to the enclosing function only. */
static void doc_function_body(Parser *p, Node *fn, Node *body, Node *signature,
                              DocAnnotation *doc) {
  Node *result = doc->returns ? doc->returns : signature ? signature->a : NULL;
  if (!body || (!result && !doc->params)) {
    return;
  }
  if (body->kind == N_BLOCK) {
    DocBinding *outer = p->doc_values;
    for (Node *stmt = body->items; stmt; stmt = stmt->next) {
      if (stmt->kind != N_VARIABLES || (stmt->flags & F_VAR)) {
        continue;
      }
      for (Node *local = stmt->items; local; local = local->next) {
        for (Node *param = fn->items; param; param = param->next) {
          if (param->a->kind == N_NAME && pattern_binds(local->a, param->a->text)) {
            doc_bind(p, param->a->text, NULL);
          }
        }
      }
    }
    for (Node *stmt = body->items; stmt; stmt = stmt->next) {
      doc_function_body(p, fn, stmt, signature, doc);
    }
    p->doc_values = outer;
    return;
  }
  if (body->kind == N_IF) {
    doc_function_body(p, fn, body->b, signature, doc);
    doc_function_body(p, fn, body->c, signature, doc);
    return;
  }
  if (body->kind == N_EXPR && body->a && body->a->kind == N_BINARY &&
      !strcmp(body->a->text, "=")) {
    Node *left = body->a->a;
    Node *parameter = doc_param_tag(doc->params, left);
    if (parameter && !doc_binding(p, left->text)) {
      doc_check_value(p, body->a->b, parameter->annotation, left->start, 1, 0);
    }
    if (left->kind == N_GET && left->a->kind == N_NAME) {
      for (Node *tag = doc->params; tag; tag = tag->next) {
        Node *type = doc_resolve(p, tag->annotation);
        if (!strcmp(tag->text, left->a->text) && type && type->kind == N_TYPE_NAME &&
            (!strcmp(type->text, "Object") || !strcmp(type->text, "Record")) &&
            type->items && type->items->kind == N_TYPE_NAME &&
            !strcmp(type->items->text, "string")) {
          doc_check_value(p, body->a->b, type->items->next, left->start, 1, 0);
        }
      }
    }
    return;
  }
  if (!result || (body->kind != N_RETURN && body != fn->a)) {
    return;
  }
  Node *value = body->kind == N_RETURN ? body->a : body;
  if (!value) {
    return;
  }
  /* An incompatible block-bodied function expression fails assignment at
   * the binding. A concise arrow is checked at its expression instead. */
  size_t at = doc->initializer && signature && !doc->returns && body->kind == N_RETURN
                  ? doc->binding_at
                  : body->start;
  if (value->kind == N_NAME && !doc_binding(p, value->text)) {
    Node *formal = signature ? signature->items : NULL;
    for (Node *param = fn->items; param; param = param->next) {
      if (param->a->kind == N_NAME && !strcmp(param->a->text, value->text)) {
        Node *tag = doc->params;
        while (tag && strcmp(tag->text, value->text)) {
          tag = tag->next;
        }
        Node *type = tag ? tag->annotation : formal ? formal->annotation : NULL;
        doc_assignment(p, value, result, doc_primitive(doc_resolve(p, type)), at, 0);
        return;
      }
      if (formal) {
        formal = formal->next;
      }
    }
  }
  doc_check_value(p, value, result, at, 1, 0);
}

typedef enum { DOC_EXPRESSION, DOC_INITIALIZER, DOC_FUNCTION } DocContext;

/* Only a leading comment annotates a declaration. An inline comment before
 * parentheses is instead an expression assertion. */
static void doc_annotation(Parser *p, Node *value, size_t offset, size_t location,
                           DocContext context, DocBinding *binding) {
  if (!offset || (!value && !binding)) {
    return;
  }
  Source *s = p->lex.source;
  if (context != DOC_EXPRESSION) {
    size_t pos = offset - 3;
    while (pos && (s->text[pos - 1] == ' ' || s->text[pos - 1] == '\t')) {
      pos--;
    }
    if (pos && s->text[pos - 1] != '\r' && s->text[pos - 1] != '\n') {
      return;
    }
  }
  const char *start = s->text + offset, *end = strstr(start, "*/");
  if (!end) {
    return;
  }
  DocAnnotation doc = {0};
  Node *prior = s->jsdoc_references;
  Node *target = doc_tags(p, start, end, &doc);
  /* The body has already been parsed. Its local documentation shares the
   * function's template parameters, but sibling functions do not. */
  if (doc.templates && value && value->kind == N_FUNCTION) {
    for (Node *ref = prior; ref && ref->start >= value->start; ref = ref->next) {
      for (Node *param = doc.templates; param; param = param->next) {
        if (!strcmp(ref->text, param->text)) {
          ref->type_parameters = param;
        }
      }
    }
  }
  if (context == DOC_FUNCTION && doc.type && doc.type->kind == N_TYPE_NAME) {
    for (Node *ref = s->jsdoc_references; ref && ref != prior; ref = ref->next) {
      if (ref->start == doc.type_at) {
        ref->b = value;
      }
    }
  }
  if (binding) {
    binding->type = doc.type                                    ? doc.type
                    : target && target->kind == N_TYPE_FUNCTION ? target
                                                                : NULL;
    binding->params = doc.params;
  }
  if (!value) {
    return;
  }
  doc_check_value(p, value, target, doc.satisfies_at, 0, 0);
  if (context == DOC_EXPRESSION) {
    if (doc.wildcard) {
      Node *cast = source_node(s, N_TYPE_NAME, doc.type_at);
      cast->a = value;
      cast->next = p->doc_assertions;
      p->doc_assertions = cast;
    }
    return;
  }
  Node *type = doc_resolve(p, doc.type);
  if (value->kind != N_FUNCTION) {
    doc_check_value(p, value, type, location, 1, 0);
    return;
  }
  if (value->flags & F_CLASS) {
    return;
  }
  if (doc.unspecified_signature ||
      (type && (doc_primitive(type) || (type->kind == N_TYPE_OBJECT && !type->a)))) {
    if (context == DOC_FUNCTION) {
      source_diagnostic(s, doc.type_at,
                        "TS8030: The type of a function declaration must match the "
                        "function's signature.");
    } else if (doc_primitive(type)) {
      Node *body = value->a;
      if (body && body->kind == N_BLOCK && body->items && !body->items->next &&
          body->items->kind == N_RETURN) {
        body = body->items->a;
      }
      const char *returned = doc_literal(body);
      if ((value->flags & F_ARROW) && returned &&
          !strcmp(returned, doc_primitive(type))) {
        location = value->start;
      }
      doc_assignment(p, value, type, "function", location, 0);
    }
  }
  if (type && type->kind == N_TYPE_OBJECT) {
    type = type->a;
  }
  Node *signature = type && type->kind == N_TYPE_FUNCTION && !type->next ? type : NULL;
  /* A function declaration contextually typed by a callback must return
   * a value. A straight-line body without a return always falls through. */
  if (context == DOC_FUNCTION && signature && signature->a &&
      signature->a->kind == N_TYPE_NAME && value->a && value->a->kind == N_BLOCK) {
    const char *result = signature->a->text;
    Node *stmt = value->a->items;
    while (stmt && (stmt->kind == N_EXPR || stmt->kind == N_VARIABLES ||
                    stmt->kind == N_EMPTY || stmt->kind == N_FUNCTION)) {
      stmt = stmt->next;
    }
    if (!stmt && strcmp(result, "void") && strcmp(result, "any") &&
        strcmp(result, "undefined") && strcmp(result, "never") &&
        !(value->flags & F_ASYNC)) {
      source_diagnostic(s, doc.type_at,
                        "TS2355: A function whose declared type is neither "
                        "'undefined', 'void', nor 'any' must return a value.");
    }
  }
  doc.binding_at = location;
  doc.initializer = context == DOC_INITIALIZER;
  DocBinding *outer = p->doc_values;
  p->doc_values = NULL;
  doc_function_body(p, value, value->a, signature, &doc);
  p->doc_values = outer;
}

/* Compare only types with a known relationship. Variance changes the
 * direction of the comparison, not the declared types of the variables. */
static int doc_disjoint(Node *source, Node *target) {
  if (!source || !target) {
    return 0;
  }
  if (source->kind == N_TYPE_ARRAY && target->kind == N_TYPE_ARRAY) {
    return doc_disjoint(source->a, target->a);
  }
  const char *to = doc_primitive(target), *from = doc_primitive(source);
  return to && ((from && strcmp(from, to)) ||
                (source->kind == N_TYPE_NAME && !strcmp(source->text, "unknown")));
}

static int doc_bad_assignment(Parser *p, Node *source, Node *target) {
  if (!source || !target) {
    return 0;
  }
  if (source->kind == N_TYPE_NAME && target->kind == N_TYPE_NAME &&
      !strcmp(source->text, target->text)) {
    Node *alias = doc_alias(p, source->text);
    Node *from = source->items, *to = target->items;
    for (Node *param = alias ? alias->type_parameters : NULL; param && from && to;
         param = param->next) {
      if (((param->flags & F_VARIANCE_IN) && doc_disjoint(to, from)) ||
          ((param->flags & F_VARIANCE_OUT) && doc_disjoint(from, to))) {
        return 1;
      }
      from = from->next;
      to = to->next;
    }
  }
  return doc_disjoint(doc_resolve(p, source), doc_resolve(p, target));
}

static void doc_expression(Parser *p, Node *expr) {
  doc_writes(p, expr);
  if (expr && expr->kind == N_CALL && expr->a && expr->a->kind == N_GET) {
    Node *root = expr->a->a;
    if (root && root->kind == N_NAME &&
        (!strcmp(root->text, "console") || !strcmp(root->text, "document"))) {
      Node *ref = source_node(root->source, N_CALL, root->start);
      ref->text = root->text;
      ref->a = root;
      ref->next = root->source->jsdoc_references;
      root->source->jsdoc_references = ref;
    }
  }
  if (!expr) {
    return;
  }
  if (expr->kind == N_CALL && expr->a && expr->a->kind == N_NAME) {
    doc_call(p, expr);
  }
  if (expr->kind == N_BINARY && !strcmp(expr->text, "=") && expr->a->kind == N_NAME) {
    DocBinding *to = doc_binding(p, expr->a->text);
    if (!to || !to->type) {
      return;
    }
    if (expr->b->kind == N_NAME) {
      DocBinding *from = doc_binding(p, expr->b->text);
      if (from && doc_bad_assignment(p, from->type, to->type)) {
        source_diagnostic(
            expr->source, expr->a->start,
            "TS2322: Type of '%s' is not assignable to the documented type of '%s'.",
            from->name, to->name);
      }
    } else {
      doc_check_value(p, expr->b, to->type, expr->a->start, 1, 0);
    }
  }
}
