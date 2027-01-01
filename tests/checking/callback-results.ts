/* What a callback returns decides a type parameter, although the types of its own
 * parameters are only known from the call. */
declare function apply<U>(work: (text: string) => U): U;
declare function both<T, U>(value: T, work: (value: T) => U): U;
declare function steps<A, B>(first: (text: string) => A, second: (value: A) => B): B;

const size: number = apply((text) => text.length);
const block: number = apply((text) => {
  return text.length;
});
const plain: number = apply(function (text) {
  return text.length;
});
const record: { size: number } = apply((text) => ({ size: text.length }));
const list: number[] = apply((text) => [text.length]);
const given: string = both(4, (value) => value.toFixed());
const second: string = steps(
  (text) => text.length,
  (value) => value.toFixed()
);

class Box<T> {
  constructor(readonly value: T) {}
  map<U>(work: (value: T) => U): Box<U> {
    return new Box<U>(work(this.value));
  }
}

const mapped: number = new Box("four").map((text) => text.length).value;
const chain: number = new Box("four")
  .map((text) => text.length)
  .map((count) => count + 1)
  .map((count) => count.toFixed())
  .map((text) => text.length).value;
const named = new Box("four").map((text) => text.length);
const later = named.map((count) => count * 2);
const sum: number = later.value + 1;

interface Table<T> {
  join<X, R>(other: Table<X>, work: (left: T, right: X) => R): Table<R>;
  to<R>(work: (value: T) => R): Table<R>;
  readonly first: T;
}

declare const words: Table<string>;
const joined: string = words
  .to((word) => word.length)
  .join(words, (count, word) => count + word.length)
  .to((count) => count.toFixed()).first;

export {};
