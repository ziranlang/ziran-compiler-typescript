export {};
interface Stage<T> {
  then<U>(work: (value: T) => U): Stage<U>;
  value: T;
}
class Same<T> implements Stage<T> {
  value: T = null as any;
  then<U>(work: (value: T) => U): Same<T> {
    return this;
  }
}
class Text<T> {
  value: string = "";
  then<U>(work: (value: T) => U): Text<U> {
    return null as any;
  }
}
const text: Stage<string> = new Text<string>();
class Right<T> implements Stage<T> {
  value: T = null as any;
  then<U>(work: (value: T) => U): Right<U> {
    return null as any;
  }
}
const wrong: Stage<string> = new Right<number>();
const right: Stage<string> = new Right<string>();
interface Pair<A, B> {
  swap(): Pair<B, A>;
  first: A;
}
class Kept<A, B> implements Pair<A, B> {
  first: A = null as any;
  swap(): Kept<A, B> {
    return this;
  }
}
