"""Offline model of proposed coordination criteria. No adapter, process, account or network."""
from itertools import permutations
from copy import deepcopy

def wake(order, cancel=False, consumed=False):
    active = {'A'}
    seen = closed = cancelled = continued = used = False
    released = 0
    trace = []
    for event in order:
        if event == 'end':
            assert active == {'A'}
            active.remove('A')
            released += 1
            closed = True
        elif event == 'grantB':
            assert not active
            active.add('B')
        elif event == 'endB':
            active.remove('B')
        elif event == 'cancel':
            cancelled = True
        elif event == 'reply':
            seen = True
        elif event == 'consume':
            assert seen and (not closed)
            used = True
        if closed and seen and (not active) and (not cancelled) and (not used) and (not continued):
            active.add('A')
            continued = True
        assert len(active) <= 1
        trace.append(tuple(active))
    assert used == consumed and continued == (not cancel and (not consumed)) and (released == 1)
    return trace

def concurrent_ready():
    current = 'producer'
    ready = {}
    waiting = {'A': 'build', 'B': 'build', 'C': 'review'}
    for event in ('unrelated', 'build', 'build'):
        for name in list(waiting):
            if waiting[name] == event:
                ready[name] = waiting.pop(name)
        assert current == 'producer'
    assert waiting == {'C': 'review'}
    current = None
    ran = []
    while ready:
        assert current is None
        current = next(iter(ready))
        del ready[current]
        ran.append(current)
        current = None
    assert ran == ['A', 'B']

class SyntheticPool:

    def __init__(self, *, target=6, hard_limit=6):
        # Both defaults belong to the original six-worker examples.
        assert target > 0 and hard_limit > 0
        self.target = target
        self.hard_limit = hard_limit
        self.window = -1
        self.provisional_growth = False
        self.rights = {}
        self.started = set()
        self.actual = set()
        self.authority = 1
        self.peak = 0
        self.events = []

    def verify(self):
        held = {i for i, x in self.rights.items() if x != 'settled'}
        assert self.actual <= held
        # A lower target can delay admission but never erase an existing right.
        assert len(held) <= self.hard_limit
        self.peak = max(self.peak, len(self.actual))
        self.events.append((len(self.actual), len(held)))

    def grant(self, key, issuer=1):
        if self.authority is None or issuer != self.authority:
            return False
        if key not in self.rights:
            if sum(v != 'settled' for v in self.rights.values()) >= min(self.target, self.hard_limit):
                return False
            self.rights[key] = 'reserved'
        self.verify()
        return True

    def begin(self, key, issuer=1):
        if self.authority is None or issuer != self.authority or self.rights.get(key) != 'reserved' or key in self.started:
            return False
        self.actual.add(key)
        self.started.add(key)
        self.verify()
        self.rights[key] = 'running'
        self.verify()
        return True

    def lose(self, key):
        self.rights[key] = 'unknown'
        self.verify()

    def finish(self, key, issuer=1):
        if self.authority is None or issuer != self.authority or key not in self.actual:
            return False
        self.actual.remove(key)
        self.verify()
        self.rights[key] = 'settled'
        self.verify()
        return True

    def feedback(self, window, rates, *, healthy=True, issuer=1):
        """Replay prequalified adjacent rates of accepted work. No live estimation."""
        if self.authority is None or issuer != self.authority or window < self.window:
            return
        # Only a late rejection may revise this window, undoing its gain once.
        if window == self.window and (healthy or not self.provisional_growth):
            return
        self.window = window
        self.provisional_growth = False
        level = self.target
        if not healthy:  # Injected peer delay or excessive rework overrides growth.
            self.target = max(1, level - 1)
            return
        running = sum(state == 'running' for state in self.rights.values())
        if running != level or 'unknown' in self.rights.values() or level not in rates:
            return
        if level > 1 and level - 1 in rates and rates[level - 1] >= rates[level]:
            self.target -= 1
        elif level < self.hard_limit and level + 1 in rates and rates[level + 1] > rates[level]:
            self.target += 1
            self.provisional_growth = True

def fault(order):
    p = SyntheticPool()
    for key in ['x1', 'x2', 'x3', 'y1', 'y2']:
        assert p.grant(key) and p.begin(key)
    winner, loser = order
    assert p.grant(winner) and (not p.grant(loser))
    snapshot = deepcopy(p.rights)
    p.rights = snapshot
    p.authority += 1
    assert not p.grant(loser)
    assert not p.begin(winner)
    assert p.grant(winner, 2) and p.begin(winner, 2) and (not p.begin(winner, 2))
    for key in ['x1', 'x2', 'x3']:
        p.lose(key)
    assert not p.grant('third', 2)
    assert p.finish('y1', 2) and p.grant('third', 2) and p.begin('third', 2)
    assert not p.finish('third', 1) and (not p.finish('y1', 2)) and (not p.grant('fourth', 2))
    assert p.finish('x1', 2) and p.grant(loser, 2) and p.begin(loser, 2)
    p.verify()
    return (len(p.events), p.peak)

def alias_pressure():
    first, second = (SyntheticPool(), SyntheticPool())
    registry = {'local': first, 'other-alias': first, 'independent': second}
    for i in range(6):
        pool = registry['local' if i % 2 else 'other-alias']
        assert pool.grant(i) and pool.begin(i)
    assert not registry['other-alias'].grant(7)
    assert registry.get('unverified') is None
    assert registry['independent'].grant(7) and second.begin(7)
    assert (first.peak, second.peak) == (6, 1)

def exclusive_shares():
    """Each central right here represents one unit of an exclusive node share."""
    shared = SyntheticPool()
    # All placements must retain this ledger. Mode changes are not simulated.
    slots = ('A1', 'A2', 'A3', 'B1', 'C1', 'D1')
    for slot in slots:
        assert shared.grant(slot) and shared.begin(slot)
    # A right can be idle locally and still charged in full at the issuer.
    workers = {}
    starts = set()

    def start(node, slot, attempt):
        if (slot[0] != node or slot not in shared.actual or slot in workers
                or attempt in starts):
            return False
        workers[slot] = attempt
        starts.add(attempt)
        assert workers.keys() <= shared.actual and len(workers) <= 6
        return True

    for i, slot in enumerate(slots[:-1]):
        assert start(slot[0], slot, i)
    shared.lose('D1')
    shared.authority = None
    independent = SyntheticPool()
    assert independent.grant('local') and independent.begin('local')
    assert not shared.grant('extra')
    assert not start('B', 'D1', 5) and not start('D', 'D1', 0)
    assert start('D', 'D1', 5) and len(workers) == 6
    shared.authority = 2
    assert not shared.grant('E1', 2)
    del workers['D1']  # Stop without surrendering the right.
    assert not shared.grant('E1', 2) and not shared.finish('D1', 1)
    # Inject proof of revocation. A timeout alone cannot produce this event.
    assert shared.finish('D1', 2) and shared.grant('E1', 2)
    assert shared.begin('E1', 2) and not shared.grant('extra', 2)
    assert not start('D', 'D1', 6) and not start('E', 'E1', 5)
    assert start('E', 'E1', 6) and len(workers) == 6 and len(starts) == 7

def compatible_order(blocked):
    impact = {'A': 4, 'B': 2, 'C': 0}
    pending = set(impact) - blocked
    order = []
    active = 6
    for returned in [0] + [1] * len(pending):
        active -= returned
        if active == 6:
            continue
        choice = min(pending, key=lambda k: (-impact[k], k))
        pending.remove(choice)
        order.append(choice)
        active += 1
        assert active <= 6
    return ''.join(order)

def blocked(any_mode, independent):
    rules = {'A': ('all', {'B'}), 'B': ('all', {'C'}), 'C': ('any' if any_mode else 'all', {'A', 'D'})}
    complete = {'D'} if independent else set()
    while True:
        new = {k for k, (mode, deps) in rules.items() if (deps <= complete if mode == 'all' else deps & complete)}
        if new <= complete:
            return set(rules) - complete
        complete |= new

def fair():
    tickets = ['old1', 'old2', 'target']
    for i in range(1, 14):
        tickets.append(f'urgent{i}')
        selected = tickets.pop(0 if i % 4 == 0 else -1)
        if selected == 'target':
            return i

def sharing():
    used = [0, 0, 0]
    floor = [0, 0, 0]
    grants = []
    machines = set()
    for t in range(100):
        # Both machines serving team zero draw against a single charge.
        hosts = ('a', 'b') if used[0] % 2 == 0 else ('b', 'a')
        eligible = [(0, host) for host in hosts] + [(1, 'c')]
        if not 25 <= t < 60:
            eligible.append((2, 'd'))
        if t == 60:
            floor[2] = min(used[0], used[1]) - used[2]
        winner, host = min(eligible, key=lambda j: (used[j[0]] + floor[j[0]], j[0]))
        machines.add(host)
        used[winner] += [1, 2, 4][winner]
        grants.append(winner)
    normalized = [a + b for a, b in zip(used, floor)]
    assert machines == set('abcd')
    assert max(normalized) - min(normalized) <= 4 and 2 in grants[60:63]
    return (used, normalized)

def priority(selected):
    dependencies = {'A': ['B'], 'B': ['C'], 'X': ['B']}
    base = {'A': 8, 'B': 1, 'C': 2, 'X': 5}
    current = base.copy()
    for _ in range(len(base)):
        for key in selected:
            for child in dependencies[key]:
                current[child] = max(current[child], current[key])
    return current['C']

def choose(candidates, held, external, fresh, all_gated, target=6):
    if not fresh or not all_gated or not adaptive(held, external, target)[1]:
        return None
    permitted = [(i, identity) for i, (identity, signed, claimed, cancelled) in enumerate(candidates) if not cancelled]
    if not permitted:
        return None
    return min(permitted, key=lambda p: (not candidates[p[0]][1], p[0]))[1]

def route(active, bounded, transferred, reported):
    if not active or not bounded:
        return ('hold', 0)
    if not transferred:
        return ('proven-unused', 1)
    if not reported:
        return ('unknown-reconcile', 1)
    return ('ack-only', 1)

def adaptive(held, external, target=6):
    occupied = len(set(held + external))
    return (max(0, occupied - target), max(0, target - occupied))

def acceptance_replay(rates):
    pool = SyntheticPool(target=3, hard_limit=9)
    for key in 'abc':
        assert pool.grant(key) and pool.begin(key)
    pool.feedback(1, rates)
    assert pool.target == 4
    pool.authority = None
    pool.feedback(1, rates, healthy=False, issuer=None)
    pool.authority = 2
    pool.feedback(1, rates, healthy=False, issuer=1)
    pool.feedback(0, rates, healthy=False, issuer=2)
    assert pool.target == 4
    pool.feedback(1, rates, healthy=False, issuer=2)
    assert pool.target == 3 and not pool.grant('d', 2)
    pool.feedback(1, rates, healthy=False, issuer=2)
    pool.feedback(1, rates, issuer=2)
    assert pool.target == 3

    # Negative first. Even at the new target, a replay cannot reopen growth.
    pool.feedback(2, rates, healthy=False, issuer=2)
    assert pool.target == 2 and pool.actual == set('abc')
    assert pool.finish('c', 2)
    pool.feedback(2, rates, issuer=2)
    assert pool.target == 2 and not pool.grant('d', 2)
    pool.feedback(3, rates, issuer=2)
    assert pool.target == 3 and pool.grant('d', 2)
    pool.feedback(3, rates, healthy=False, issuer=2)
    assert pool.target == 2 and pool.rights['d'] == 'reserved'
    assert not pool.grant('extra', 2)

def target_replay():
    # Historical reference minutes accepted per hour at matched loads.
    # The fixture knows each plateau. The pool uses only adjacent observations.
    small = {n: min(n, 3) for n in range(1, 13)}
    large = {n: min(n, 9) for n in range(1, 13)}

    # Offer the same demand to independent accounts in shared observation windows.
    baseline, first, second, limited = [], [], [], []
    runs = (
        (SyntheticPool(hard_limit=12), None, baseline),
        (SyntheticPool(hard_limit=12), small, first),
        (SyntheticPool(hard_limit=12), large, second),
        (SyntheticPool(hard_limit=5), large, limited),
    )
    for window in range(5):
        for task in range(12):
            key = window, task
            for pool, _, _ in runs:
                if pool.grant(key):
                    assert pool.begin(key)
        for pool, rates, trace in runs:
            trace.append(len(pool.actual))
            if rates is not None:
                pool.feedback(window, rates)
        for pool, _, _ in runs:
            for key in sorted(pool.actual):
                assert pool.finish(key)

    assert baseline == [6] * 5
    assert first == [6, 5, 4, 3, 3] and second == [6, 7, 8, 9, 9]
    assert limited == [5] * 5
    acceptance_replay(large)
    ready = [('manual', True, True, False)]
    assert choose(ready, [1, 2], [2, 3], True, True, first[-1]) is None
    assert choose(ready, [1, 2], [2, 3], True, True, second[-1]) == 'manual'

    pool = SyntheticPool(target=3, hard_limit=9)
    for key in 'abc':
        assert pool.grant(key) and pool.begin(key)
    pool.feedback(1, {3: 3})  # No comparable evidence.
    assert pool.target == 3
    pool.feedback(2, large)
    assert pool.target == 4 and pool.grant('d') and pool.begin('d')
    pool.authority = 2
    pool.feedback(2, large, issuer=2)  # Replayed after handoff.
    pool.feedback(3, large, issuer=1)
    assert pool.target == 4
    pool.feedback(3, large, healthy=False, issuer=2)
    assert pool.target == 3 and not pool.grant('next', 2)
    pool.lose('a')
    pool.feedback(4, large, issuer=2)  # Three running plus one unresolved.
    assert pool.target == 3 and pool.rights['a'] == 'unknown'
    assert pool.finish('b', 2) and not pool.grant('next', 2)
    assert pool.grant('a', 2) and not pool.begin('a', 2)
    assert not pool.finish('a', 1) and pool.finish('a', 2)
    pool.feedback(5, large, issuer=2)  # A release is not evidence for growth.
    assert pool.target == 3
    assert pool.grant('next', 2) and pool.begin('next', 2)
    assert not pool.grant('extra', 2)
    return baseline, first, second

def timed_fault(winner, replicated):
    """Every worker mark below is a fixture observation independent of the grant journal."""
    pool = SyntheticPool()
    workers = set()
    starts = []
    trace = []

    def sample(t, event):
        held = {k for k, v in pool.rights.items() if v != 'settled'}
        unknown = {k for k, v in pool.rights.items() if v == 'unknown'}
        assert workers <= held and len(held) <= 6
        trace.append((t, event, len(workers), len(held), len(unknown), len(unknown - workers)))

    def start(t, unit):
        assert pool.begin(unit, pool.authority)
        starts.append(unit)
        workers.add(unit)
        sample(t, 'start ' + unit)

    def grant(t, unit):
        assert pool.grant(unit, pool.authority)
        sample(t, 'grant ' + unit)
    peer = 'B' if winner == 'A' else 'A'
    for unit in (winner + '1', winner + '2', peer + '1', peer + '2', peer + '3'):
        grant(0, unit)
        start(0, unit)
    sixth = winner + '3'
    grant(1, sixth)
    assert not pool.grant(peer + '4')
    sample(1, 'lost acknowledgement and issuer outage')
    committed = pool.rights.copy()
    pool.authority = None
    assert not pool.grant('C1') and (not pool.begin(sixth))
    sample(2, 'no exclusive issuer or no majority')
    # Inject recovery times. No real quorum, service or peer.
    restored = 3 if replicated else 4
    pool.rights = committed
    pool.authority = 2
    assert not pool.grant('C1', 1)
    assert not pool.begin(sixth, 1)
    grant(restored, sixth)
    start(restored, sixth)
    assert not pool.begin(sixth, 2)
    assert sorted(workers) == ['A1', 'A2', 'A3', 'B1', 'B2', 'B3']
    for unit in ('A1', 'A2', 'A3'):
        pool.lose(unit)
        sample(5, 'unreachable ' + unit)
    assert not pool.grant('C1', 2)
    workers.remove('A1')
    sample(7, 'stop invisible to issuer')
    assert not pool.grant('C1', 2)
    workers.remove('B1')
    sample(8, 'connected stop')
    assert pool.finish('B1', 2)
    sample(8, 'confirmed return')
    grant(8, 'C1')
    start(8, 'C1')
    assert not pool.finish('C1', 1)
    assert not pool.grant('D1', 2)
    sample(9, 'stale return refused')
    assert pool.finish('A1', 2)
    for key in ('A2', 'A3'):
        assert key in workers and pool.rights[key] == 'unknown'
        pool.rights[key] = 'running'
    sample(11, 'reconciled')
    grant(11, peer + '4')
    start(11, peer + '4')
    # Integrate unresolved and idle rights independently in virtual seconds.
    exposure, idle = (sum(((b[0] - a[0]) * a[column] for a, b in zip(trace, trace[1:]))) for column in (4, 5))
    assert (exposure, idle) == (18, 4)
    assert len(starts) == len(set(starts))
    return trace

def manual_trace():
    observed = {'A1', 'A2', 'A3', 'B1', 'B2'}
    managed = ['A1', 'A2', 'A3']
    reports = ['A1', 'B1', 'B1', 'B2']
    assert set(managed + reports) == observed
    human = ('manual', True, True, False)
    background = ('automated', False, True, False)
    assert choose([background, human], managed, reports, True, True) == 'manual'
    managed.append('C1')
    observed.add('C1')
    # Background work committed before the second manual request.
    waits = []
    for t in (1, 3):
        if t == 3:
            managed.remove('C1')
            observed.remove('C1')
        assert set(managed + reports) == observed
        if choose([human], managed, reports, True, True):
            waits.append(t - 1)
    assert waits == [2]
    assert choose([(*human[:3], True)], managed, reports, True, True) is None
    assert choose([human], managed, reports, False, True) is None
    assert choose([human], managed, reports, True, False) is None
    actual = observed | {'B3', 'B4'}
    assert adaptive(managed, reports + ['B3', 'B4']) == (len(actual) - 6, 0) == (1, 0)
    return [0, *waits]
if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('run with assertions enabled')
    # Check missing authority below capacity so exhaustion cannot mask a grant.
    outage = SyntheticPool()
    assert outage.grant('held') and outage.begin('held') and outage.grant('queued')
    outage.authority = None
    for stale in (None, 1):
        assert not outage.grant('extra', stale)
        assert not outage.begin('queued', stale)
        assert not outage.finish('held', stale)
    assert outage.rights == {'held': 'running', 'queued': 'reserved'}

    sequences = set(permutations(['end', 'grantB', 'endB', 'reply', 'reply']))
    legal = [s for s in sequences if s.index('end') < s.index('grantB') < min(s.index('endB'), s.index('reply'))]
    for order in legal:
        wake(order)
        wake(('cancel',) + order, True)
    wake(('end', 'grantB', 'reply', 'cancel', 'endB', 'reply'), True)
    wake(('reply', 'end', 'reply'))
    wake(('reply', 'cancel', 'end', 'reply'), True)
    wake(('reply', 'consume', 'end', 'reply'), consumed=True)
    concurrent_ready()
    for order in permutations(['hostA', 'hostB']):
        print('capacity checks, peak', fault(order))
    alias_pressure()
    exclusive_shares()
    print('disconnected shares with one ledger, 1 scenario')
    assert compatible_order(set()) == 'ABC' and compatible_order({'A'}) == 'BC'
    print('alias cases 1, compatible orders 2')
    for any_mode in (True, False):
        for independent in (True, False):
            assert bool(blocked(any_mode, independent)) != (any_mode and independent)
    assert [priority(s) for s in ['ABX', 'BX', 'B']] == [8, 5, 2]
    assert fair() == 12
    print('wake schedules', len(legal) * 2 + 4, 'multi-waiter', 1, 'graph cases', 4, 'inheritance', 3, 'guard', fair(), 'slot-seconds gross and virtual', sharing())
    candidates = [('auto', False, True, False), ('human', True, True, False)]
    external = [1, 4, 4, 5]
    held = [1, 2, 3]
    assert choose(candidates, held, external, True, True) == 'human'
    assert choose(candidates, held + [6], external, True, True) is None
    assert choose(candidates, held, external, True, False) is None
    assert choose(candidates, held, external, False, True) is None
    assert adaptive(held, external + [6, 7]) == (1, 0)
    assert adaptive(held, external + [6]) == (0, 0)
    assert adaptive(held + [4], external) == (0, 1)
    candidates[1] = ('human', True, True, True)
    assert choose(candidates, held, external, True, True) == 'auto'
    assert [route(*s) for s in [(0, 1, 0, 0), (1, 0, 0, 0), (1, 1, 0, 0), (1, 1, 1, 0), (1, 1, 1, 1)]] == [('hold', 0), ('hold', 0), ('proven-unused', 1), ('unknown-reconcile', 1), ('ack-only', 1)]
    print('manual and external 5, adaptive 3, dispatch cases 5')
    for host in ('A', 'B'):
        for majority in (False, True):
            rows = timed_fault(host, majority)
            print(host, 'majority' if majority else 'single', len(rows), 'observed peak', max((row[2] for row in rows)), 'held peak', max((row[3] for row in rows)))
    print('manual waits (s)', manual_trace())
    print('occupied per window, fixed and two feedback traces', target_replay())
