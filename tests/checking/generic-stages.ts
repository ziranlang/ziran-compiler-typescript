/* A generic class whose methods return it with their own type parameters, and the
 * interface that it implements. Every method leads to all the others again. */
interface Stage<T> {
  future(): Future<T>;
  then<U>(work: (value: T) => U): Stage<U>;
  compose<U>(work: (value: T) => Stage<U>): Stage<U>;
  combine<U, R>(other: Stage<U>, work: (left: T, right: U) => R): Stage<R>;
  either<U>(other: Stage<T>, work: (value: T) => U): Stage<U>;
  both<U>(other: Stage<U>, work: (left: T, right: U) => void): Stage<void>;
  handle<U>(work: (value: T | null, error: Error | null) => U): Stage<U>;
  done(work: (value: T) => void): Stage<T>;
  after(other: Stage<any>): Stage<void>;
}

class Future<T> implements Stage<T> {
  constructor(readonly value: T) {}
  future(): Future<T> {
    return this;
  }
  then<U>(work: (value: T) => U): Future<U> {
    return new Future<U>(work(this.value));
  }
  compose<U>(work: (value: T) => Stage<U>): Future<U> {
    return work(this.value).future();
  }
  combine<U, R>(other: Stage<U>, work: (left: T, right: U) => R): Future<R> {
    return new Future<R>(work(this.value, other.future().value));
  }
  either<U>(other: Stage<T>, work: (value: T) => U): Future<U> {
    return this.then(work);
  }
  both<U>(other: Stage<U>, work: (left: T, right: U) => void): Future<void> {
    return this.combine(other, work);
  }
  handle<U>(work: (value: T | null, error: Error | null) => U): Future<U> {
    return new Future<U>(work(this.value, null));
  }
  done(work: (value: T) => void): Future<T> {
    work(this.value);
    return this;
  }
  after(other: Stage<any>): Future<void> {
    return new Future<void>(undefined);
  }
}

function failed<U>(error: U): Future<U> {
  return new Future<U>(error);
}

function empty<U>(): Future<U | null> {
  return new Future<U | null>(null);
}

/* The result type decides U through the interface of the class. */
function stage<U>(): Stage<U | null> {
  return empty();
}

const text: Stage<string> = new Future<string>("a");
const size: Stage<number> = text.then((value) => value.length).combine(text, (left, right) => left + right.length);
const none: Stage<string | null> = stage<string>();
const code: Stage<number> = failed(4).compose((value) => size.then((other) => other + value));
if (size.future().value !== 2 || none.future().value !== null || code.future().value !== 6) {
  throw new Error("stages");
}
export {};
