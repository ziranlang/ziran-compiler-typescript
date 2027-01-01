export {};
declare function apply<U>(work: (text: string) => U): U;
declare function steps<A, B>(first: (text: string) => A, second: (value: A) => B): B;

const size: string = apply((text) => text.length);
const second: number = steps(
  (text) => text.length,
  (value) => value.trim()
);

interface Table<T> {
  to<R>(work: (value: T) => R): Table<R>;
  readonly first: T;
}

declare const words: Table<string>;
words.to((word) => word.length).to((count) => count.trim());
const wrong: string = words.to((word) => word.length).first;
apply((text) => text.missing);
