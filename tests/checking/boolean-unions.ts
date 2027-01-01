type Optional = undefined | false;

declare const flag: boolean;
declare const view: DataView;

const parts: Optional | true = flag;
const named: 'auto' | true | false = flag;
const order: number = view.getUint16(0, flag) + view.getInt32(0, flag);
view.setFloat64(0, order, flag);

function forward<T extends boolean>(value: T): Optional | true {
  return value;
}

export const results = [parts, named, order, forward(flag)];
