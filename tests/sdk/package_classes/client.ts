// The same program runs against the library source and its compiled image.
import {
  Point,
  Multi,
  holder,
  Both,
  pairs,
  opt,
  cb,
  Pair,
  build,
  Lots,
  cast,
  Lamp,
  Gen,
  Tagged
} from "./library";
import type { Make, Named, Side, Step } from "./library";
const p: Point = new Point(2);
console.log(p.x, p.add(1, 2, 3), Point.origin, Point.make(8).x, p instanceof Point);
console.log(
  new Multi(1).v,
  new Multi("a", 2).v,
  holder.new(4),
  Both(1),
  new Both("q").s
);
console.log(
  pairs("a", 1, 2).length,
  pairs<string>("a", "b")[0],
  opt(1),
  opt(1, 2, "x", "y"),
  cb((...xs) => xs.length),
  cb((a, b) => a + b)
);
console.log(new Pair(1, "b").a, new Pair("b", 1).first(), build(Point));
console.log(new Lots("a").s, new Lots().s, Lots.tag);
const g = new Gen(3);
const q: string = Tagged("a", "b");
console.log(Gen.tag, q, Tagged.tag, g);
const make: Make = Both;
const none: Named | null = null;
console.log(new make("z").s, none);
const side: Side = "left";
const step: Step = (x) => x + 1;
console.log(side, step(1));
const Inner = function (x: string) {
  return { s: x };
} as unknown as Make;
const Named: any = function (this: any) {
  this.s = "white";
};
const direct = new (
  function (this: any) {
    this.s = "green";
  } as any
)();
console.log(
  new Lamp("red").s,
  new Inner("blue").s,
  direct.s,
  new Named().s,
  Named.name
);
const refused: any[] = [
  (x: string) => x,
  async function () {},
  function* () {},
  {
    method() {}
  }.method
];
for (const callee of refused) {
  try {
    new callee("x");
    console.log("constructed");
  } catch (error) {
    console.log((error as Error).name);
  }
}
console.log(cast);
