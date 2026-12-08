const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
assert.doesNotMatch(fs.readFileSync('art/styles/house.css','utf8'), /@keyframes\s+po-walk\b|\.po-walk\s*\{/, 'obsolete walk CSS removed');
const source = fs.readFileSync('art/src/house/rooms.js', 'utf8');
const { rooms, roomFor, walkRoute, OBSTACLES, W, H, HALL } = vm.runInNewContext(source + '\n;({rooms: ROOMS, roomFor, walkRoute, OBSTACLES, W: WORLD_W, H: WORLD_H, HALL: HALL_Y})');
assert.deepEqual(Array.from(rooms, r => r.id), ['engineering','research','verification','operations','review','server','lounge']);
const capacity = {engineering:9, research:6, verification:4, operations:2, review:7, server:0, lounge:6};
for (const room of rooms) {
  assert.ok(room.id && room.name && room.label && room.rect && room.colour && room.shade && room.icon && room.door);
  assert.equal(room.desks.length, capacity[room.id], room.id + ' capacity');
  const {x, y, w, h} = room.rect;
  assert.ok(x >= 0 && y >= 0 && x + w <= W && y + h <= H, room.id + ' inside the building');
  for (const d of room.desks) {
    assert.ok(['behind','chair','stand'].includes(d.seat) && ['up','down','left','right'].includes(d.dir));
    assert.ok(d.x >= x && d.x <= x + w && d.y >= y && d.y <= y + h, `${room.id} slot ${d.x},${d.y} inside its room`);
  }
  const keys = room.desks.map(d => d.x + ',' + d.y);
  assert.equal(new Set(keys).size, keys.length, room.id + ' slots are distinct');
}
for (const [job, expected] of [
  [{state:'preparing', role:'research',department:'Research'}, 'Operations'],
  [{state:'publishing', role:'research',department:'Operations'}, 'Review desk'],
  [{state:'validating', role:'research',department:'Engineering'}, 'Verification'],
  [{state:'implementing', role:'research',department:'Engineering'}, 'Research'],
  [{state:'repairing', role:'frontend',department:'Research'}, 'Engineering'],
  [{state:'queued'}, 'Lounge'], [{state:'waiting_quota'}, 'Lounge'],
  [{department:'Research'}, 'Research'],
]) assert.equal(roomFor(job).name, expected);
// Every handoff between any two slots stays on the floor: orthogonal, inside the
// building, through door gaps, and never through walls or furniture footprints.
let routes = 0;
for (const from of rooms.filter(r => r.desks.length)) for (const a of from.desks)
  for (const to of rooms.filter(r => r.desks.length)) for (const b of to.desks) {
    const points = walkRoute(from, a, to, b);
    routes++;
    assert.deepEqual(Array.from(points[0]), [a.x, a.y]);
    assert.deepEqual(Array.from(points.at(-1)), [b.x, b.y]);
    assert.ok(points.some(p => p[1] === HALL), 'uses the hallway');
    for (let i = 1; i < points.length; i++) {
      const [x1, y1] = points[i-1], [x2, y2] = points[i];
      assert.ok(x1 === x2 || y1 === y2, 'orthogonal path');
      const steps = Math.max(Math.abs(x2 - x1), Math.abs(y2 - y1));
      for (let n = 0; n <= steps; n++) {
        const x = x1 + (x2 - x1) * n / (steps || 1), y = y1 + (y2 - y1) * n / (steps || 1);
        assert.ok(x >= 10 && x <= 950 && y >= 34 && y <= 548, `outside the building: ${from.id} → ${to.id} at ${x},${y}`);
        const hit = OBSTACLES.find(r => x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h);
        assert.ok(!hit, `route crosses a wall or furniture: ${from.id} → ${to.id} at ${x},${y} ${JSON.stringify(hit)}`);
      }
    }
  }
console.log(`PASS seven-room mapping, capacities and ${routes} obstacle-free handoff routes`);
