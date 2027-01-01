export {};
declare const flag: boolean;
const half: undefined | false = flag;
const other: 'auto' | true = flag;
function forward<T extends boolean>(value: T): 'auto' | false {
  return value;
}
forward(flag);
