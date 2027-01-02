import { expect, test } from "vitest";
import { CAMPS } from "./terrain";

// Riot Map11 Vultures1–6 spawn locators. The large monster sits at the edge,
// so its position alone is not the centre of the full Raptor clearing.
const raptors = {
  "blue-raptors": [[6706.678, 5521.044], [6929.628, 5647.934], [7060.458, 5499.274], [6962.718, 5354.354], [6852.229, 5227.084], [7106.229, 5266.084]],
  "red-raptors": [[7986.997, 9471.389], [7886.997, 9312.39], [7756.997, 9451.389], [7854.389, 9610.474], [7997.229, 9772.084], [7724.229, 9724.084]],
};

for (const [id, spawns] of Object.entries(raptors)) {
  test(`${id} is centred on the whole group rather than its large monster`, () => {
    const spot = CAMPS.find((c) => c.id === id)!.spot;
    const x = spot.u * 15350 - 250;
    const y = spot.v * 15350 - 250;
    expect(x).toBeCloseTo(spawns.reduce((sum, p) => sum + p[0], 0) / 6, 2);
    expect(y).toBeCloseTo(spawns.reduce((sum, p) => sum + p[1], 0) / 6, 2);
  });
}
