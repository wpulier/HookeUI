import { expect, test, vi } from 'vitest';
import { destinationsMatching, type Destination } from './workspace-search';

const open = vi.fn();
const places: Destination[] = [
  {id:'research', name:'Researchers', kind:'Workspace', keywords:'background study', open},
  {id:'t:1', name:'Leaf research', kind:'Tab', open},
  {id:'p:1', name:'Leaf research', kind:'Project', open},
  {id:'camera', name:'Choose a specimen', kind:'Workspace', keywords:'camera live feed', open},
];

test('search disambiguates same-named tabs and Projects and can find the camera by intent', () => {
  expect(destinationsMatching(places, ' TAB  leaF ')).toEqual([places[1]]);
  expect(destinationsMatching(places, 'Leaf proJ')).toEqual([places[2]]);
  expect(destinationsMatching(places, 'camera feed')).toEqual([places[3]]);
  expect(destinationsMatching(places, 'background')).toEqual([places[0]]);
  expect(destinationsMatching(places, 'unknown')).toEqual([]);
  expect(open).not.toHaveBeenCalled();
});

test('a matching name precedes a keyword, otherwise the original order is stable', () => {
  expect(destinationsMatching(places, '')).toEqual(places);
  expect(destinationsMatching(places, 'research')).toEqual(places.slice(0,3));
  expect(destinationsMatching([places[2],places[0]], 'research')).toEqual([places[0],places[2]]);
});
