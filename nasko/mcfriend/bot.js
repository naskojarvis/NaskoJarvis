// Nasko's own Minecraft player. Talks to Python in lines of JSON: orders come in on stdin, news goes out on stdout.
'use strict';
const mineflayer = require('mineflayer');
const { pathfinder, Movements, goals } = require('mineflayer-pathfinder');
const Vec3 = require('vec3');
const [host, port, name, version, friend] = process.argv.slice(2);
const out = (o) => process.stdout.write(JSON.stringify(o) + '\n');
for (const k of ['log', 'info', 'warn', 'error']) console[k] = () => {};          // libraries must not disturb the lines of JSON
if (!/^(127\.0\.0\.1|localhost)$/.test(host)) { out({ type: 'end', why: 'I only join worlds on this PC.' }); process.exit(2); }

const bot = mineflayer.createBot({ host, port: +port, username: name, version: version || false, auth: 'offline', hideErrors: true });
bot.loadPlugin(pathfinder);
let job = 0, busy = '', guard = null, eating = false, following = null, lastHurt = 0;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
class Stopped extends Error {}
const alive = (n) => { if (n !== job) throw new Stopped('stopped'); };
const plain = (s) => String(s || '').toLowerCase().trim().replace(/^minecraft:/, '').replace(/[\s-]+/g, '_');
const pos = (p) => ({ x: Math.floor(p.x), y: Math.floor(p.y), z: Math.floor(p.z) });

// ---------------------------------------------------------------- knowing things
const FOOD = () => bot.registry.foodsByName || {};
const items = () => bot.inventory.items();
const count = (test) => items().filter((i) => test(i.name)).reduce((n, i) => n + i.count, 0);
const have = () => { const o = {}; for (const i of items()) o[i.name] = (o[i.name] || 0) + i.count; return o; };
const GROUPS = { wood: /_log$|_stem$/, log: /_log$|_stem$/, logs: /_log$|_stem$/, tree: /_log$/, trees: /_log$/, dirt: /^(dirt|grass_block)$/, stone: /^(stone|cobblestone|deepslate|cobbled_deepslate|granite|diorite|andesite)$/, cobblestone: /^(stone|cobblestone)$/, coal: /coal_ore$/, iron: /iron_ore$/, gold: /gold_ore$/, diamond: /diamond_ore$/, diamonds: /diamond_ore$/, copper: /copper_ore$/, redstone: /redstone_ore$/, lapis: /lapis_ore$/, emerald: /emerald_ore$/, sand: /^(red_)?sand$/, ore: /_ore$/, ores: /_ore$/, leaves: /_leaves$/ };
const DROPS = { stone: 'cobblestone', coal: 'coal', iron: 'raw_iron', gold: 'raw_gold', diamond: 'diamond', diamonds: 'diamond', copper: 'raw_copper', redstone: 'redstone', lapis: 'lapis_lazuli', emerald: 'emerald' };
function blockTest(what) {
  const w = plain(what), s = w.replace(/_?blocks?$/, ''), g = GROUPS[w] || GROUPS[s] || GROUPS[s.replace(/_ore$/, '')]; if (g) return (n) => g.test(n);
  const all = Object.keys(bot.registry.blocksByName), exact = [w, s, s.replace(/s$/, '')].find((x) => all.includes(x)); if (exact) return (n) => n === exact;
  if (all.some((n) => n.includes(s))) return (n) => n.includes(s); return null;
}
const HOSTILE = /zombie|skeleton|creeper|spider|witch|slime|phantom|drowned|husk|stray|pillager|vindicator|evoker|ravager|silverfish|blaze|hoglin|magma_cube|bogged|breeze|creaking|vex|guardian/;
const isMob = (e) => e && e !== bot.entity && e.type !== 'player' && e.name;
const nearest = (test, far = 24) => Object.values(bot.entities).filter((e) => isMob(e) && test(e) && e.position.distanceTo(bot.entity.position) < far).sort((a, b) => a.position.distanceTo(bot.entity.position) - b.position.distanceTo(bot.entity.position))[0];
function person(who) { const w = (who || friend || '').toLowerCase(), list = Object.values(bot.players).filter((p) => p.username !== bot.username); return (list.find((p) => p.username.toLowerCase() === w) || (list.length === 1 ? list[0] : null))?.entity || (() => { const e = Object.values(bot.entities).filter((x) => x !== bot.entity && x.type === 'player'); return e.length === 1 ? e[0] : null; })(); }
const state = () => ({ position: pos(bot.entity.position), health: Math.round(bot.health), food: Math.round(bot.food), busy: busy || 'nothing', dimension: String(bot.game.dimension).replace('minecraft:', ''), time: bot.time.timeOfDay < 12500 ? 'day' : 'night', items: have(), holding: bot.heldItem?.name || 'nothing', near: [...new Set(Object.values(bot.entities).filter((e) => e !== bot.entity && e.position.distanceTo(bot.entity.position) < 20).map((e) => e.username || e.name))].slice(0, 12), sees_blocks: seen() });
function seen() { const o = {}; for (const w of ['tree', 'coal', 'iron', 'diamond', 'crafting_table', 'furnace', 'chest', 'water', 'bed']) { const t = w === 'bed' ? (n) => /_bed$/.test(n) : w === 'water' ? (n) => n === 'water' : blockTest(w); const b = t && bot.findBlock({ matching: (x) => t(x.name), maxDistance: 32 }); if (b) o[w] = Math.round(b.position.distanceTo(bot.entity.position)); } return o; }

// ---------------------------------------------------------------- moving
function moves(dig = true) { const m = new Movements(bot); m.canDig = dig; m.allowSprinting = true; m.maxDropDown = 4; m.allow1by1towers = true; const base = bot.registry.itemsByName; m.scafoldingBlocks = ['dirt', 'cobblestone', 'netherrack', 'cobbled_deepslate'].map((n) => base[n]?.id).filter((x) => x !== undefined); for (const n of ['chest', 'furnace', 'crafting_table', 'glass', 'barrel', 'white_bed', 'oak_door']) if (bot.registry.blocksByName[n]) m.blocksCantBreak.add(bot.registry.blocksByName[n].id); return m; }
async function go(goal, n, seconds = 60, dig = true) {
  bot.pathfinder.setMovements(moves(dig)); let over = false; const t = setTimeout(() => { over = true; bot.pathfinder.setGoal(null); }, seconds * 1000);
  try { await bot.pathfinder.goto(goal); } catch (e) { alive(n); throw new Error(over ? 'It takes too long to get there.' : /No path/i.test(e.message) ? 'I find no way there.' : 'I got stuck on the way.'); } finally { clearTimeout(t); } alive(n);
}
const to = (p, d, n, s) => go(new goals.GoalNear(p.x, p.y, p.z, d), n, s);

// ---------------------------------------------------------------- hands
const BEST = ['netherite', 'diamond', 'iron', 'golden', 'stone', 'wooden'];
async function toolFor(block) { const kind = { 'mineable/pickaxe': 'pickaxe', 'mineable/axe': 'axe', 'mineable/shovel': 'shovel', 'mineable/hoe': 'hoe' }[String(block.material || '').split(';')[0]] || (/log|wood|plank/.test(block.name) ? 'axe' : /dirt|sand|gravel|grass_block/.test(block.name) ? 'shovel' : 'pickaxe'); const t = BEST.map((m) => items().find((i) => i.name === `${m}_${kind}`)).find(Boolean); if (t) await bot.equip(t, 'hand').catch(() => {}); }
async function weapon() { const t = BEST.flatMap((m) => [`${m}_sword`, `${m}_axe`]).map((n) => items().find((i) => i.name === n)).find(Boolean); if (t && bot.heldItem?.name !== t.name) await bot.equip(t, 'hand').catch(() => {}); }
async function eat() { if (eating || bot.food > 16 || busy === 'fighting') return; const f = items().filter((i) => FOOD()[i.name] && !/rotten|spider_eye|poison|pufferfish|chorus/.test(i.name)).sort((a, b) => FOOD()[b.name].foodPoints - FOOD()[a.name].foodPoints)[0]; if (!f) return; eating = true; try { await bot.equip(f, 'hand'); await bot.consume(); } catch { /* interrupted */ } eating = false; }
async function pickUp(n, near = 8) { for (let i = 0; i < 10; i++) { const d = Object.values(bot.entities).filter((e) => e.name === 'item' && e.position.distanceTo(bot.entity.position) < near).sort((a, b) => a.position.distanceTo(bot.entity.position) - b.position.distanceTo(bot.entity.position))[0]; if (!d) return; try { await to(d.position, 0.6, n, 6); } catch (e) { if (e instanceof Stopped) throw e; return; } await sleep(150); } }

async function collect(what, want, n) {
  const test = blockTest(what); if (!test) throw new Error(`I don't know the block ${what}.`);
  const drop = DROPS[plain(what)] || null, before = have(), gained = () => { const now = have(); return drop ? (now[drop] || 0) - (before[drop] || 0) : Object.keys(now).filter((k) => test(k) || k === 'cobblestone' && test('stone')).reduce((s, k) => s + Math.max(0, now[k] - (before[k] || 0)), 0); };
  let broken = 0, bad = new Set(), miss = 0;
  while (Math.max(gained(), 0) < want && broken < want * 3 + 6) {
    alive(n); await eat(); alive(n);
    const spots = bot.findBlocks({ matching: (b) => test(b.name), maxDistance: 48, count: 24 }).filter((p) => !bad.has(String(p))); if (!spots.length) { if (broken || miss) break; throw new Error(`I see no ${what} within 48 blocks.`); }
    const p = spots.sort((a, b) => a.distanceTo(bot.entity.position) + Math.abs(a.y - bot.entity.position.y) - b.distanceTo(bot.entity.position) - Math.abs(b.y - bot.entity.position.y))[0];
    try { await go(new goals.GoalLookAtBlock(p, bot.world, { reach: 4 }), n, 45); const b = bot.blockAt(p); if (!b || !test(b.name)) { bad.add(String(p)); continue; } await toolFor(b); alive(n); if (!b.canHarvest(bot.heldItem?.type ?? null)) throw new Error(`I need a better tool for ${b.name.replace(/_/g, ' ')}.`); await bot.dig(b, true); broken++; await sleep(250); await pickUp(n); }
    catch (e) { if (e instanceof Stopped || /better tool/.test(e.message)) throw e; alive(n); bad.add(String(p)); if (++miss > 8) break; }
    out({ type: 'progress', text: `${Math.max(0, gained())} of ${want} ${what}` });
  }
  const got = Math.max(0, gained()); if (!got) throw new Error(`I couldn't get any ${what}.`); return `I got ${got} ${drop || what}.`;
}
async function fight(e, n) { busy = 'fighting'; await weapon(); const end = Date.now() + 40000; while (e.isValid && Date.now() < end) { alive(n); const d = e.position.distanceTo(bot.entity.position); if (d > 3) { bot.pathfinder.setMovements(moves(false)); bot.pathfinder.setGoal(new goals.GoalFollow(e, 2), true); } else { await bot.lookAt(e.position.offset(0, (e.height || 1.6) * .8, 0), true); bot.attack(e); await sleep(/_sword$/.test(bot.heldItem?.name || '') ? 620 : 900); } await sleep(60); } bot.pathfinder.setGoal(null); return !e.isValid; }

async function craft(what, amount, n, depth = 0) {
  const w = plain(what), item = bot.registry.itemsByName[w] || bot.registry.itemsByName[w.replace(/s$/, '')] || (w === 'planks' ? bot.registry.itemsByName[(items().find((i) => /_log$/.test(i.name))?.name || 'oak_log').replace('_log', '_planks')] : null); if (!item) throw new Error(`I don't know what ${what} is.`); if (depth > 6) throw new Error(`I'm missing something for ${item.name}.`);
  const table = async () => { let t = bot.findBlock({ matching: bot.registry.blocksByName.crafting_table.id, maxDistance: 24 }); if (!t) { if (!count((x) => x === 'crafting_table')) await craft('crafting_table', 1, n, depth + 1); t = await put('crafting_table', n); } await to(t.position, 2, n, 30); return bot.blockAt(t.position); };
  const all = [...bot.recipesAll(item.id, null, false), ...bot.recipesAll(item.id, null, true)]; if (!all.length) throw new Error(`${item.name.replace(/_/g, ' ')} can't be crafted.`);
  const start = count((x) => x === item.name);
  for (let tries = 0; count((x) => x === item.name) - start < amount && tries < 40; tries++) {
    alive(n); let r = bot.recipesFor(item.id, null, 1, null)[0], t = null; if (!r) { const near = all.some((x) => x.requiresTable) && ready(all.filter((x) => x.requiresTable)); if (near) { t = await table(); r = bot.recipesFor(item.id, null, 1, t)[0]; } }
    if (!r) { const best = all.map((x) => ({ x, need: missing(x) })).sort((a, b) => cost(a.need) - cost(b.need))[0]; const [id, k] = Object.entries(best.need)[0] || []; const m = bot.registry.items[id]?.name; if (!m) throw new Error(`I can't craft ${item.name} here.`); if (/_planks$|^stick$/.test(m) || /crafting_table/.test(m)) { await craft(m, k, n, depth + 1); continue; } throw new Error(`For ${item.name.replace(/_/g, ' ')} I still need ${k} ${m.replace(/_/g, ' ')}.`); }
    await bot.craft(r, 1, t); await sleep(120);
  }
  const made = count((x) => x === item.name) - start; if (made < 1) throw new Error(`I couldn't craft ${item.name}.`); return `I made ${made} ${item.name.replace(/_/g, ' ')}.`;
}
const missing = (r) => { const need = {}; for (const d of r.delta) if (d.count < 0) { const lack = -d.count - bot.inventory.count(d.id, d.metadata); if (lack > 0) need[d.id] = lack; } return need; }; const ready = (list) => list.some((r) => !Object.keys(missing(r)).length);
const cost = (need) => Object.entries(need).reduce((s, [id, k]) => { const m = bot.registry.items[id].name, stem = m.replace(/_planks$/, ''); return s + k * (/_planks$/.test(m) ? (count((x) => x === `${stem}_log`) ? .5 : 20) : m === 'stick' ? 1 : 30); }, 0);
async function put(what, n) { const it = items().find((i) => i.name === plain(what)); if (!it) throw new Error(`I have no ${what}.`); const me = bot.entity.position.floored(); for (const [x, z] of [[1, 0], [0, 1], [-1, 0], [0, -1], [2, 0], [0, 2], [-2, 0], [0, -2], [1, 1], [-1, -1]]) for (const y of [0, 1, -1]) { const spot = me.offset(x, y, z), under = bot.blockAt(spot.offset(0, -1, 0)), here = bot.blockAt(spot); if (here && /air$|^(short_)?grass$|snow$/.test(here.name) && under && under.boundingBox === 'block') { alive(n); await bot.equip(it, 'hand'); try { await bot.placeBlock(under, new Vec3(0, 1, 0)); return bot.blockAt(spot); } catch { /* next place */ } } } throw new Error('There is no room to put it down.'); }

async function build(kind, n, o = {}) {
  const size = Math.max(3, Math.min(9, o.size || 5)), high = Math.max(2, Math.min(5, o.height || 3)), me = bot.entity.position.floored(), at = me.offset(2, 0, 2), todo = [];
  if (kind === 'wall') for (let y = 0; y < high; y++) for (let x = 0; x < size; x++) todo.push(at.offset(x, y, 0)); else if (kind === 'tower') { for (let y = 0; y < high * 2; y++) todo.push(at.offset(0, y, 0)); } else if (kind === 'bridge') { const f = bot.entity.yaw, dx = Math.round(-Math.sin(f)), dz = Math.round(-Math.cos(f)); for (let i = 1; i <= size * 3; i++) todo.push(me.offset(dx * i, -1, dz * i)); }
  else { const mid = Math.floor(size / 2); for (let y = 0; y < high; y++) for (let x = 0; x < size; x++) for (let z = 0; z < size; z++) if ((x === 0 || z === 0 || x === size - 1 || z === size - 1) && !(x === mid && z === 0 && y < 2)) todo.push(at.offset(x, y, z)); for (let x = 0; x < size; x++) for (let z = 0; z < size; z++) todo.push(at.offset(x, high, z)); }
  const good = (i) => /planks$|^cobblestone$|^stone$|^dirt$|_log$|bricks?$|^cobbled_deepslate$|^sandstone$/.test(i.name), need = todo.filter((p) => bot.blockAt(p)?.boundingBox !== 'block').length, got = items().filter(good).reduce((s, i) => s + i.count, 0); if (got < need && bot.game.gameMode !== 'creative') throw new Error(`I need ${need} blocks for that and have ${got}. Let me collect some first.`);
  let done = 0, skipped = 0;
  for (const p of todo) { alive(n); const b = bot.blockAt(p); if (b?.boundingBox === 'block') { done++; continue; } const it = items().filter(good).sort((a, c) => c.count - a.count)[0]; if (!it) break; try { await bot.equip(it, 'hand'); await go(new goals.GoalPlaceBlock(p, bot.world, { range: 4 }), n, 25, false); const side = [[0, -1, 0], [1, 0, 0], [-1, 0, 0], [0, 0, 1], [0, 0, -1], [0, 1, 0]].map((v) => new Vec3(...v)).find((v) => bot.blockAt(p.plus(v))?.boundingBox === 'block'); if (!side) { skipped++; continue; } await bot.placeBlock(bot.blockAt(p.plus(side)), side.scaled(-1)); done++; } catch (e) { if (e instanceof Stopped) throw e; skipped++; } if (done % 8 === 0) out({ type: 'progress', text: `${done} of ${todo.length} blocks` }); }
  if (done < todo.length * .5) throw new Error(`I only managed ${done} of ${todo.length} blocks.`); return `The ${kind} is up: ${done} of ${todo.length} blocks${skipped ? `, ${skipped} spots I couldn't reach` : ''}.`;
}

// ---------------------------------------------------------------- orders
const DO = {
  async follow(o, n) { const p = person(o.player); if (!p) throw new Error("I can't see you. Come closer."); following = p.username || friend; bot.pathfinder.setMovements(moves(false)); bot.pathfinder.setGoal(new goals.GoalFollow(p, 2), true); return 'Right behind you.'; },
  async come(o, n) { const p = person(o.player); if (!p) throw new Error("I can't see you. Come closer."); await to(p.position, 2, n, 90); return "I'm here."; },
  async go(o, n) { await go(o.y === undefined || o.y === null ? new goals.GoalNearXZ(+o.x, +o.z, 2) : new goals.GoalNear(+o.x, +o.y, +o.z, 2), n, 240); return "I'm there."; },
  collect: (o, n) => collect(o.what, Math.max(1, Math.min(128, o.count || 1)), n), craft: (o, n) => craft(o.what, Math.max(1, Math.min(64, o.count || 1)), n),
  async place(o, n) { await put(o.what, n); return `I put down the ${o.what}.`; }, build: (o, n) => build(plain(o.what || 'house').replace(/hut|home|shelter/, 'house'), n, o),
  async attack(o, n) { const w = plain(o.what || ''), any = !w || /mob|monster|everything/.test(w); let k = 0; for (let i = 0; i < Math.min(20, o.count || 1); i++) { const e = nearest((x) => (any ? HOSTILE.test(x.name) : x.name.includes(w.replace(/s$/, ''))), 40); if (!e) break; if (await fight(e, n)) k++; await pickUp(n); } if (!k) throw new Error(`I see no ${o.what || 'monsters'} near me.`); return `I beat ${k}.`; },
  async guard(o) { guard = o.on === false ? null : { player: o.player || friend }; if (guard) await DO.follow(o); return guard ? "I'll protect you." : 'I stopped guarding.'; },
  async give(o, n) { const p = person(o.player); if (!p) throw new Error("I can't see you."); const w = plain(o.what), it = w === 'everything' ? items() : items().filter((i) => i.name === w || i.name.includes(w.replace(/s$/, ''))); if (!it.length) throw new Error(`I have no ${o.what}.`); await to(p.position, 3, n, 60); await bot.lookAt(p.position.offset(0, 1.2, 0), true); let left = o.count || 9999, k = 0; for (const i of it) { const q = Math.min(left, i.count); await bot.toss(i.type, null, q); left -= q; k += q; if (left <= 0) break; } return `Here you go: ${k} ${o.what}.`; },
  async sleep(o, n) { const b = bot.findBlock({ matching: (x) => /_bed$/.test(x.name), maxDistance: 32 }); if (!b) throw new Error('I see no bed.'); await to(b.position, 2, n, 45); try { await bot.sleep(b); } catch (e) { throw new Error(/day|night/i.test(e.message) ? "I can only sleep at night." : 'Someone is in the bed, or monsters are near.'); } return 'Good night.'; },
  async store(o, n) { const b = bot.findBlock({ matching: (x) => /^(chest|barrel)$/.test(x.name), maxDistance: 32 }); if (!b) throw new Error('I see no chest.'); await to(b.position, 2, n, 45); const c = await bot.openContainer(b); let k = 0; try { for (const i of items()) if (!/pickaxe|sword|axe|shovel|torch|shield|helmet|chestplate|leggings|boots/.test(i.name) && !FOOD()[i.name]) { await c.deposit(i.type, null, i.count); k += i.count; } } catch { /* the chest is full */ } c.close(); return `I put ${k} things into the chest.`; },
  async wear() { let k = 0; for (const [part, slot] of [['helmet', 'head'], ['chestplate', 'torso'], ['leggings', 'legs'], ['boots', 'feet']]) { const a = ['netherite', 'diamond', 'iron', 'chainmail', 'golden', 'leather'].map((m) => items().find((i) => i.name === `${m}_${part}`)).find(Boolean); if (a) { await bot.equip(a, slot); k++; } } return k ? `I put on ${k} pieces of armour.` : 'I have no armour.'; },
  async say(o) { bot.chat(String(o.text || '').replace(/^\/+/, '').slice(0, 200)); return 'Said.'; }, async status() { return state(); }, async stop() { return 'I stopped.'; },
};
const STILL = new Set(['say', 'status']);            // these don't interrupt what he is doing
async function order(o) {
  if (!DO[o.do]) { out({ type: 'result', id: o.id, ok: false, text: `I can't do ${o.do}.` }); return; }
  let n = job; if (!STILL.has(o.do)) { n = ++job; following = null; if (o.do !== 'guard') guard = null; bot.pathfinder.setGoal(null); bot.stopDigging?.(); bot.clearControlStates(); busy = o.do === 'stop' ? '' : [o.do, o.what].filter(Boolean).join(' '); }
  try { const text = await DO[o.do](o, n); out({ type: 'result', id: o.id, ok: true, text }); } catch (e) { out({ type: 'result', id: o.id, ok: false, text: e instanceof Stopped ? 'I was called to something else.' : e.message }); }
  if (n === job && !STILL.has(o.do) && !following) busy = '';
}
let line = ''; process.stdin.on('data', (d) => { line += d; const all = line.split('\n'); line = all.pop(); for (const l of all) { try { const o = JSON.parse(l); if (o.do === 'quit') { bot.quit(); setTimeout(() => process.exit(0), 400); } else order(o); } catch { /* not an order */ } } }); process.stdin.on('end', () => process.exit(0));

// ---------------------------------------------------------------- what happens to him
bot.once('spawn', () => { out({ type: 'joined', version: bot.version, state: state() }); setInterval(() => { if (bot.entity) out({ type: 'state', ...state() }); }, 5000); });
bot.on('chat', (who, text) => { if (who !== bot.username) out({ type: 'chat', who, text: String(text).slice(0, 300) }); });
bot.on('health', () => { if (bot.food < 15) eat(); if (bot.health < 7 && Date.now() - lastHurt > 20000) { lastHurt = Date.now(); out({ type: 'event', text: `I'm badly hurt, ${Math.round(bot.health)} of 20 health.` }); } });
bot.on('death', () => { job++; following = null; guard = null; busy = ''; out({ type: 'event', text: `I died at ${Object.values(pos(bot.entity.position)).join(', ')}. My things are there.` }); });
bot.on('playerJoined', (p) => { if (p.username !== bot.username) out({ type: 'event', text: `${p.username} is in the world.`, quiet: true }); });
let defending = false; setInterval(async () => {        // he defends himself, and the user when he is on guard
  if (!bot.entity || defending || busy === 'fighting' || bot.game?.gameMode === 'creative') return; const p = guard && person(guard.player), e = nearest((x) => HOSTILE.test(x.name) && x.name !== 'creeper' && (x.position.distanceTo(bot.entity.position) < 4.5 || (p && x.position.distanceTo(p.position) < 9)), 20); if (!e || (busy && !guard && busy !== 'follow')) return;
  defending = true; const n = job, was = busy, f = following; try { await fight(e, n); } catch { /* a new order came */ } defending = false; if (n === job) { busy = was; const q = f && person(f); if (q) { bot.pathfinder.setMovements(moves(false)); bot.pathfinder.setGoal(new goals.GoalFollow(q, 2), true); } }
}, 700);
const bye = (why) => { out({ type: 'end', why: String(typeof why === 'string' ? why : JSON.stringify(why)).slice(0, 300) }); setTimeout(() => process.exit(0), 100); };
bot.on('kicked', bye); bot.on('error', (e) => bye(e.message)); bot.on('end', bye); process.on('uncaughtException', (e) => out({ type: 'event', text: 'Something went wrong: ' + e.message.slice(0, 120), quiet: true }));
