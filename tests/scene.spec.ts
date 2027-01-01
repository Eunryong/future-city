import { describe, it, expect } from 'vitest';
import { ProductActorsGroup } from '../src/scene/ProductActors';
import type { components } from '../src/types';

type HouseItem = components['schemas']['HouseItem'];
type PoiItem = components['schemas']['PoiItem'];

describe('ProductActorsGroup', () => {
  it('instantiates and resets idle positions', () => {
    const mockHouse: HouseItem = {
      id: 'house_1',
      buildingId: 'bldg_1',
      isModel: true,
      isResidentHome: true,
      modelBadge: { en: 'Model', ko: '모형' },
      name: { en: 'Resident Home', ko: '주민의 집' },
      roadNodeId: 'node_1',
      interiorPoint: [0, 10, 0],
      doorPoint: [0, 10, 5],
      drivewayPolyline: [[0, 10, 5], [0, 10, 15]],
      drivewayWidthMeters: 4,
      drivewayLengthMeters: 10,
    };
    const mockPoi: PoiItem = {
      id: 'poi_1',
      buildingId: 'bldg_2',
      category: 'hospital',
      name: { en: 'Hospital', ko: '병원' },
      x: 100,
      y: 10,
      z: 100,
      roadNodeId: 'node_2',
      roadPoint: [100, 10, 105],
      dronePadPoint: [100, 15, 100],
      nightDestinationAllowed: true,
    };

    const actors = new ProductActorsGroup(mockHouse, mockPoi, mockPoi);
    expect(actors.root).toBeDefined();
    expect(actors.root.children.length).toBeGreaterThan(0);

    const follow = actors.updateAtClock(0, 0);
    expect(follow).toBeNull();
  });
});
