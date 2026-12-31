#include "parser.h"
#include "../../core/frontend.h"
#include "../../../ui/html/document.h"
#include <ctype.h>
#include <stdlib.h>
#include <string.h>

/* Decode JSX literals exactly once. Expressions in braces use ordinary JS
 * strings. A trailing semicolon is required even for names like amp. */
static void jsx_literal(Source *source, Node *node, const char *text, size_t length) {
  node->text = text;
  node->text_length = length;
  if (!memchr(text, '&', length)) {
    return;
  }
  // The shortest named reference is four bytes and can emit at most eight.
  if (length > (SIZE_MAX - 1) / 2) {
    source_error(source, node->start, "JSX literal is too long");
  }
  char *out = source_alloc(source->arena, length * 2 + 1);
  size_t n = 0;
  for (size_t i = 0; i < length; i++) {
    if (text[i] == '&') {
      char decoded[8];
      size_t bytes;
      size_t used =
          html_terminated_reference(text + i + 1, length - i - 1, decoded, &bytes);
      if (used) {
        memcpy(out + n, decoded, bytes);
        n += bytes;
        i += used;
        continue;
      }
    }
    out[n++] = text[i];
  }
  out[n] = 0;
  node->text = out;
  node->text_length = n;
}

static char *jsx_text(Source *s, size_t from, size_t to) {
  char *out = source_alloc(s->arena, to - from + 1);
  size_t n = 0, at = from;
  int lines = 0;
  while (at < to) {
    size_t start = at;
    while (at < to && s->text[at] != '\n') {
      at++;
    }
    size_t end = at;
    if (lines) {
      while (start < end && isspace((unsigned char)s->text[start])) {
        start++;
      }
    }
    if (at < to) {
      while (end > start && isspace((unsigned char)s->text[end - 1])) {
        end--;
      }
    }
    if (end > start) {
      if (n && lines) {
        out[n++] = ' ';
      }
      for (size_t j = start; j < end; j++) {
        if (s->text[j] != '\r') {
          out[n++] = s->text[j];
        }
      }
    }
    if (at < to) {
      at++;
    }
    lines++;
  }
  return out;
}

static const char *attribute_name(Parser *p) {
  const char *name = parse_name(p);
  int qualified = 0;
  while (token_is(&p->lex, "-") || (!qualified && token_is(&p->lex, ":"))) {
    char separator = token_is(&p->lex, ":") ? ':' : '-';
    if (separator == ':') {
      qualified = 1;
    }
    lex_next(&p->lex);
    const char *part = parse_name(p);
    size_t a = strlen(name), b = strlen(part);
    char *joined = source_alloc(p->lex.source->arena, a + b + 2);
    memcpy(joined, name, a);
    joined[a] = separator;
    memcpy(joined + a + 1, part, b);
    name = joined;
  }
  return name;
}

/* Keep a qualified tag as an ordinary property access so lexical scope,
 * property diagnostics and evaluation work just as in a function call. */
static const char *tag_name(Parser *p, Node *element) {
  Lexer *l = &p->lex;
  size_t start = l->token.start;
  if (token_is(l, ">")) {
    return "";
  }
  const char *name = attribute_name(p);
  if (strchr(name, ':')) {
    return name;
  }
  Node *path = NULL;
  if (element && !strcmp(name, "this")) {
    path = source_node(l->source, N_NAME, start);
    path->text = name;
  }
  while (token_take(l, ".")) {
    if (element && !path) {
      path = source_node(l->source, N_NAME, start);
      path->text = name;
    }
    const char *part = parse_name(p);
    if (element) {
      Node *get = source_node(l->source, N_GET, start);
      get->a = path;
      get->text = part;
      path = get;
    }
    size_t a = strlen(name), b = strlen(part);
    char *joined = source_alloc(l->source->arena, a + b + 2);
    memcpy(joined, name, a);
    joined[a] = '.';
    memcpy(joined + a + 1, part, b + 1);
    name = joined;
  }
  if (element) {
    element->b = path;
  }
  return name;
}

static int named_in(const char *name, const char *const *names) {
  while (*names && strcmp(*names, name)) {
    names++;
  }
  return *names != NULL;
}

/* A browser shows nothing for a shape that stands in an HTML element. */
static void check_shape(const Node *parent, const Node *child) {
  static const char *const shapes[] = {"circle",  "ellipse",  "g",    "line", "path",
                                       "polygon", "polyline", "rect", "text", NULL};
  static const char *const blocks[] = {
      "article", "aside", "body", "button", "div",    "footer", "form",
      "h1",      "h2",    "h3",   "h4",     "h5",     "h6",     "header",
      "label",   "li",    "main", "nav",    "ol",     "p",      "section",
      "span",    "td",    "th",   "ul",     "window", NULL};
  if (!child->b && !parent->b && named_in(child->text, shapes) &&
      named_in(parent->text, blocks)) {
    char message[128];
    snprintf(message, sizeof message,
             "<%s> is an SVG shape and shows nothing outside <svg>", child->text);
    source_warning(child->source, child->start, message);
  }
}

/* JSX attribute quotes delimit raw text, including backslashes and newlines.
 * Only the token after '=' uses this rule. Braces switch back to JavaScript. */
static int attribute_literal(Source *s, Token *t) {
  char quote = s->text[t->start];
  if (quote != '\'' && quote != '"') {
    return 0;
  }
  size_t from = t->start + 1;
  const char *end = memchr(s->text + from, quote, s->length - from);
  if (!end) {
    source_syntax_error(s, t->start, "TS1002: Unterminated string literal.");
  }
  t->kind = TOK_STRING;
  t->text_length = end - (s->text + from);
  t->text = source_text(s->arena, s->text + from, t->text_length);
  t->end = from + t->text_length + 1;
  return 1;
}

static _Noreturn void missing_close(Node *n) {
  if (!*n->text) {
    source_syntax_error(n->source, n->start,
                        "TS17014: JSX fragment has no corresponding closing tag.");
  }
  source_syntax_error(n->source, n->start,
                      "TS17008: JSX element '%s' has no corresponding closing tag.",
                      n->text);
}

static Node *element(Parser *p, Node *parent, Node *root) {
  Lexer *l = &p->lex;
  Source *s = l->source;
  Node *n = source_node(s, N_JSX, l->token.start);
  if (!root) {
    root = n;
  }
  token_expect(l, "<");
  if (token_is(l, "/")) {
    source_syntax_error(s, n->start, "TS1128: Declaration or statement expected.");
  }
  if (token_is(l, ":") || token_is(l, ".")) {
    source_syntax_error(s, n->start, "TS1109: Expression expected.");
  }
  n->text = tag_name(p, n);
  Node *tail = NULL;
  /* A shift operator in JavaScript is a tag terminator followed by JSX text. */
  while ((l->token.kind == TOK_END || s->text[l->token.start] != '>') &&
         !token_is(l, "/")) {
    if (l->token.kind == TOK_END) {
      missing_close(n);
    }
    Node *prop = source_node(s, N_PROPERTY, l->token.start);
    if (token_take(l, "{")) {
      token_expect(l, "...");
      prop->text = "";
      prop->flags |= F_SPREAD;
      prop->a = parse_expression(p, 2);
      token_expect(l, "}");
      parse_append(&n->items, &tail, prop);
      continue;
    }
    if (l->token.kind != TOK_NAME) {
      source_syntax_error(s, l->token.start, "TS1003: Identifier expected.");
    }
    prop->text = attribute_name(p);
    if (token_is(l, "=")) {
      static const LexerRules quotes = {.symbol = attribute_literal};
      const LexerRules *prior = l->rules;
      l->rules = &quotes;
      lex_next(l);
      l->rules = prior;
      if (l->token.kind == TOK_STRING) {
        prop->a = source_node(s, N_STRING, l->token.start);
        jsx_literal(s, prop->a, l->token.text, l->token.text_length);
        lex_next(l);
      } else if (token_is(l, "<")) {
        prop->a = element(p, NULL, NULL);
        lex_next(l);
      } else if (token_take(l, "{")) {
        if (token_is(l, "...")) {
          source_syntax_error(s, l->token.start, "TS1109: Expression expected.");
        }
        if (token_is(l, "}")) {
          source_diagnostic(
              s, prop->start,
              "TS17000: JSX attributes must only be assigned a non-empty expression.");
          prop->a = source_node(s, N_EMPTY, l->token.start);
        } else {
          prop->a = parse_expression(p, 1);
        }
        prop->flags |= F_THUNK;
        if (!token_take(l, "}")) {
          source_syntax_diagnostic(s, l->token.start, "TS1005: '}' expected.");
          if (token_is(l, ";") || l->token.kind == TOK_END) {
            missing_close(root);
          }
        }
      } else {
        source_syntax_diagnostic(s, l->token.start,
                                 "TS1145: '{' or JSX element expected.");
        prop->a = source_node(s, N_EMPTY, l->token.start);
        if (token_is(l, "}")) {
          lex_next(l);
        }
      }
    } else {
      prop->a = source_node(s, N_BOOL, prop->start);
      prop->a->number = 1;
    }
    parse_append(&n->items, &tail, prop);
  }
  if (token_take(l, "/")) {
    if (!token_is(l, ">")) {
      source_syntax_error(s, l->token.start, "TS1005: '>' expected.");
    }
    l->at = l->token.end;
    return n;
  }
  size_t at = l->token.start + 1;
  Node *children = NULL, *last = NULL;
  for (;;) {
    if (at >= s->length) {
      missing_close(root);
    }
    if (s->text[at] == '<' && at + 1 < s->length && s->text[at + 1] == '/') {
      l->at = at + 2;
      lex_next(l);
      const char *close = tag_name(p, NULL);
      if (strcmp(close, n->text)) {
        if (!*n->text) {
          source_syntax_error(
              s, at, "TS17015: Expected corresponding closing tag for JSX fragment.");
        }
        if (parent && !strcmp(parent->text, close)) {
          missing_close(n);
        }
        source_syntax_diagnostic(
            s, at, "TS17002: Expected corresponding JSX closing tag for '%s'.",
            n->text);
      }
      if (!token_is(l, ">")) {
        source_syntax_error(s, l->token.start, "TS1005: '>' expected.");
      }
      l->at = l->token.end;
      break;
    }
    if (s->text[at] == '<') {
      l->at = at;
      lex_next(l);
      Node *child = element(p, n, root);
      check_shape(n, child);
      parse_append(&children, &last, child);
      at = l->at;
      continue;
    }
    if (s->text[at] == '{') {
      l->at = at + 1;
      lex_next(l);
      if (!token_is(l, "}")) {
        Node *expr = source_node(s, N_JSX_EXPR, at);
        if (token_is(l, "<") && l->token.end < s->length &&
            s->text[l->token.end] == '/') {
          source_syntax_error(s, l->token.start, "TS1109: Expression expected.");
        }
        if (token_take(l, "...")) {
          expr->flags |= F_SPREAD;
        }
        expr->a = parse_expression(p, 1);
        parse_append(&children, &last, expr);
      }
      if (!token_is(l, "}")) {
        /* Resume as JSX text at the unexpected token. Retain an earlier
         * unmatched opening tag if recovery reaches the end of the file. */
        source_syntax_diagnostic(s, l->token.start, "TS1005: '}' expected.");
        at = l->token.start;
        continue;
      }
      at = l->token.end;
      continue;
    }
    size_t start = at;
    while (at < s->length && s->text[at] != '<' && s->text[at] != '{') {
      if (s->text[at] == '}' || s->text[at] == '>') {
        source_syntax_diagnostic(
            s, at,
            s->text[at] == '}' ? "TS1381: Unexpected token. Did you mean '&rbrace;'?"
                               : "TS1382: Unexpected token. Did you mean '&gt;'?");
      }
      at++;
    }
    char *text = jsx_text(s, start, at);
    if (*text) {
      Node *part = source_node(s, N_STRING, start);
      jsx_literal(s, part, text, strlen(text));
      parse_append(&children, &last, part);
    }
  }
  n->a = children;
  return n;
}

Node *parse_jsx(Parser *p) {
  Node *n = element(p, NULL, NULL);
  /* Only adjacent expression roots require a wrapper. Siblings inside a
   * parent and JSX-valued attributes are parsed by element directly. */
  Lexer next = p->lex;
  lex_next(&next);
  if (token_take(&next, "<")) {
    int adjacent = token_is(&next, ">");
    if (next.token.kind == TOK_NAME) {
      lex_next(&next);
      adjacent = token_is(&next, ">") || token_is(&next, "/") || token_is(&next, "{") ||
                 next.token.kind == TOK_NAME;
    }
    if (adjacent) {
      source_syntax_error(n->source, n->start,
                          "TS2657: JSX expressions must have one parent element.");
    }
  }
  return n;
}
