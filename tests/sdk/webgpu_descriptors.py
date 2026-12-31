"""Check WebGPU dictionary structure and diagnostics against the pinned TypeScript library."""
from dom_event_maps import check


def main():
    check('''const device: GPUDeviceDescriptor = {
  label: "adapter", defaultQueue: {label: "primary"}, requiredFeatures: ["shader-f16"],
  requiredLimits: {maxBindGroups: 1, maxTextureDimension2D: undefined}
};
function limits(d: GPUDeviceDescriptor): number | undefined { return d.requiredLimits?.maxBindGroups; }
function canvas(ctx: GPUCanvasContext): GPUTexture { return ctx.getCurrentTexture(); }
function features(g: GPU): boolean { return g.wgslLanguageFeatures.has("feature"); }
function bind(b: GPUBufferBinding): number { return b.buffer.size; }
function offsets(values: Uint32Array<ArrayBufferLike>): ArrayBufferLike { return values.buffer; }
const texture: GPUTextureDescriptor = {size: {width: 4}, format: "rgba8unorm", usage: 1};''', [])
    check('''function unknown(d: GPUImaginaryDescriptor) {}
function typo(d: GPUDeviceDescriptor) { return d.requiredLimts; }
const excess: GPUDeviceDescriptor = {unexpectedKey: 1};
const queue: GPUDeviceDescriptor = {defaultQueue: {label: 1}};
const feature: GPUDeviceDescriptor = {requiredFeatures: ["not-a-feature"]};
const limit: GPUDeviceDescriptor = {requiredLimits: {maxBindGroups: "one"}};
const size: GPUTextureDescriptor = {size: {width: false}, usage: 1, format: "rgba8unorm"};
const incomplete: GPUTextureDescriptor = {usage: 1, format: "rgba8unorm"};
function read(d: GPUDeviceDescriptor): string { return d.requiredLimits!.maxBindGroups!; }
function resource(b: GPUBufferBinding): string { return b.buffer.size; }
function invalid(v: Uint32Array<ArrayBuffer | string>) {}''',
          [(1, 2304), (2, 2551), (3, 2353), (4, 2322), (5, 2322), (6, 2322),
           (7, 2322), (8, 2741), (9, 2322), (10, 2322), (11, 2344)])
    print('PASS WebGPU dictionaries, resource fields and 11 invalid declarations')


if __name__ == '__main__':
    main()
