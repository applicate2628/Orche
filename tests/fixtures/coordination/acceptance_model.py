"""Offline model of proposed coordination criteria. No adapter, process, account or network."""
from itertools import permutations, product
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

    def __init__(self, *, target, hard_limit=None):
        assert target > 0 and (hard_limit is None or hard_limit > 0)
        self.external = set()
        self.fresh = self.all_gated = True
        self.issued = {}
        self.sample = set()
        self.observed = {}
        self.previous = None
        self.target = target
        self.hard_limit = hard_limit
        self.window = -1
        self.next_observation = 0
        self.revisable_step = None
        self.rights = {}
        self.started = {}
        self.actual = set()
        self.authority = 1
        self.peak = 0
        self.events = []

    def held(self):
        return {i for i, x in self.rights.items() if x not in ('settled', 'unused')}

    def unsettled_launches(self):
        # A disconnect retains the launch. A reservation alone has no outcome.
        return self.held().intersection(self.started)

    def verify(self):
        held = self.held()
        assert self.actual <= held
        # A lower target can delay admission but never erase an existing right.
        assert self.hard_limit is None or len(held) <= self.hard_limit
        self.peak = max(self.peak, len(self.actual))
        self.events.append((len(self.actual), len(held)))

    def eligible(self, key):
        # The executor rechecks the reservation without charging it twice.
        return admissible(key, self.held() - {key}, self.external, self.fresh,
                          self.all_gated, self.target, self.hard_limit)

    def grant_next(self, candidates, issuer=1):
        _, room = adaptive(self.held(), self.external, self.target, self.hard_limit)

        def pending(key):
            state = self.rights.get(key)
            return key not in self.external and (state == 'reserved' or (state is None and room > 0))

        key = preferred(candidates, pending)
        if key is not None and self.eligible(key) and self.grant(key, issuer):
            return key
        return None

    def grant(self, key, issuer=1):
        if self.authority is None or issuer != self.authority:
            return False
        state = self.rights.get(key)
        if state is None or (state == 'reserved' and self.issued[key] != issuer):
            if not self.eligible(key):
                return False
            self.rights[key] = 'reserved'
            self.issued[key] = issuer
        self.verify()
        return True  # Replaying a receipt never creates a second right.

    def begin(self, key, issuer=1):
        if (self.authority is None or issuer != self.authority or self.issued.get(key) != issuer
                or self.rights.get(key) != 'reserved' or key in self.started or not self.eligible(key)):
            return False
        self.actual.add(key)
        self.started[key] = issuer
        self.verify()
        self.rights[key] = 'running'
        self.verify()
        return True

    def lose(self, key):
        assert key in self.held()
        self.rights[key] = 'unknown'
        self.verify()

    def return_unused(self, key, evidence, issuer=1):
        """Reconcile non-delivery for the original grant under the current issuer."""
        if (self.authority is None or issuer != self.authority
                or self.rights.get(key) not in ('reserved', 'unknown')
                or evidence != ('proven-unused', 1, (key, self.issued[key]))
                or key in self.started or key in self.external):
            return False
        self.rights[key] = 'unused'  # Fence delayed starts without recording a completion.
        self.verify()
        return True

    def finish(self, key, issuer=1):
        if self.authority is None or issuer != self.authority or key not in self.actual:
            return False
        self.actual.remove(key)
        self.verify()
        self.rights[key] = 'settled'
        self.verify()
        return True

    def record(self, window, attempts, step, *, quality_pending=False):
        self.window = window
        self.sample = {(key, self.started[key]) for key in attempts}
        self.revisable_step = step if step > 0 or (quality_pending and step == 0) else None
        self.target = max(1, self.target + step)

    def feedback(self, window, rates, *, rejection=None, issuer=1):
        """Replay adjacent historical rates or a rejected (attempt, launch generation)."""
        if self.authority is None or issuer != self.authority or window < self.window:
            return
        if window == self.window:
            # The current owner can reconcile the old owner's original attempt.
            if self.revisable_step is not None and rejection in self.sample:
                if self.revisable_step > 0:
                    self.previous = None
                self.record(window, (), -1)
            return
        unsettled = self.unsettled_launches()
        if rejection is not None:
            if rejection in {(key, self.started[key]) for key in unsettled}:
                self.record(window, (), -1)
            return
        running = {key for key, state in self.rights.items() if state == 'running'}
        level = self.target
        step = 0
        if len(running) == level and self.comparable() and level in rates:
            if level > 1 and level - 1 in rates and rates[level - 1] >= rates[level]:
                step = -1
            elif self.can_grow() and level + 1 in rates and rates[level + 1] > rates[level]:
                step = 1
        self.record(window, unsettled, step, quality_pending=True)

    def comparable(self):
        return (self.fresh and self.all_gated and not self.external
                and 'unknown' not in self.rights.values())

    def can_grow(self):
        return self.hard_limit is None or self.target < self.hard_limit

    def observe(self, window, cohort, loads, outcomes, requests, issuer=1):
        """One synthetic hour. One attempt per original task, matched within cohort."""
        if (self.authority is None or issuer != self.authority
                or window < self.window or window < self.next_observation):
            return
        level = self.target
        # Only an observation closes a measured hour. Historical feedback
        # can advance the decision window without sampling settlements.
        gap = window != self.next_observation
        self.next_observation = window + 1
        # Consume all settlements across a gap without crediting a rate.
        settled = {key for key, state in self.rights.items() if state == 'settled'}
        new = settled - self.observed.keys()
        for key in settled:
            if self.observed.get(key) is None:
                self.observed[key] = outcomes.get(key)
        if window == self.window:
            # Feedback already decided this window. Retire its settlements once.
            return
        if (gap or not self.comparable() or loads != [level] * 6 or len(new) < 6
                or requests != outcomes.keys()
                or any(outcomes.get(key) is None for key in new)
                or not outcomes.items() <= self.observed.items()):
            # No rate credit. Either a reachable or lost launch may still be refused.
            self.record(window, self.unsettled_launches(), 0, quality_pending=True)
            return
        accepted = sum(outcomes[key] for key in new)
        step = 0
        if accepted < len(new):  # This fixture tolerates no rework.
            step = -1
            self.previous = None
        else:
            if self.previous is None:
                step = 1
            else:
                group, prior_level, prior_count = self.previous
                if group != cohort:
                    step = -1  # Recheck the lower neighbor with the new mix.
                elif level == prior_level + 1:
                    step = 1 if accepted > prior_count else -1
                elif level == prior_level - 1 and accepted < prior_count:
                    step = 1
            self.previous = cohort, level, accepted
        self.record(window, new, 0 if step > 0 and not self.can_grow() else step)

def fault(order):
    p = SyntheticPool(target=6)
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
    first, second = (SyntheticPool(target=6), SyntheticPool(target=6))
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
    shared = SyntheticPool(target=6)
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
    independent = SyntheticPool(target=6)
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

def choose(candidates, held, external, fresh, all_gated, target, hard_limit=None):
    occupied = set(held).union(external)
    key = preferred(candidates, lambda identity: identity not in occupied)
    if admissible(key, held, external, fresh, all_gated, target, hard_limit):
        return key
    return None

def admissible(key, held, external, fresh, all_gated, target, hard_limit):
    return (fresh and all_gated and key not in held and key not in external
            and adaptive(held, external, target, hard_limit)[1] > 0)

def preferred(candidates, eligible=lambda key: True):
    permitted = [(i, identity) for i, (identity, signed, claimed, cancelled) in enumerate(candidates)
                 if not cancelled and eligible(identity)]
    if not permitted:
        return None
    return min(permitted, key=lambda p: (not candidates[p[0]][1], p[0]))[1]

def route(grant, active, bounded, transferred, reported):
    """Report the disposition and number of dispatch attempts for the original grant."""
    if not active or not bounded:
        return ('hold', 0, grant)
    if transferred == 0 and reported == 0:
        return ('proven-unused', 1, grant)
    if transferred != 1 or reported != 1:
        return ('unknown-reconcile', 1, grant)
    return ('ack-only', 1, grant)

def adaptive(held, external, target, hard_limit=None):
    occupied = len(set(held).union(external))
    bound = target if hard_limit is None else min(target, hard_limit)
    return (max(0, occupied - bound), max(0, bound - occupied))

def admission_replay():
    peaks = []
    for limit, expected in ((None, 9), (5, 5)):
        pool = SyntheticPool(target=9, hard_limit=limit)
        for issuer in (1, 2):
            if issuer == 2:
                # Restore committed state, then fill the same pool from empty.
                pool = deepcopy(pool)
                pool.authority = 2
                assert not pool.grant('stale', 1) and not pool.grant('extra', 2)
                for key in sorted(pool.actual):
                    assert pool.finish(key, 2)
            for task in range(12):
                key = issuer, task
                if pool.grant(key, issuer):
                    assert pool.begin(key, issuer)
            assert len(pool.actual) == expected
            peaks.append(len(pool.actual))
        pool.target = 3
        assert len(pool.actual) == expected
        while len(pool.actual) >= 3:
            assert not pool.grant('extra', 2)
            assert pool.finish(min(pool.actual), 2)
        assert pool.grant('extra', 2) and pool.begin('extra', 2)

    pool = SyntheticPool(target=9, hard_limit=5)
    for key in 'abcd':
        assert pool.grant(key) and pool.begin(key)
    queue = [('auto', False, True, False), ('manual', True, True, False)]
    for report in ('outside', 'outside', 'a'):
        pool.external.add(report)
        assert preferred(queue) == 'manual' and pool.grant_next(queue) is None
        assert not pool.grant('auto') and not pool.begin('manual')
    assert pool.finish('b')
    for flag in ('fresh', 'all_gated'):
        setattr(pool, flag, False)
        assert pool.grant_next(queue) is None
        setattr(pool, flag, True)
    assert pool.grant_next(queue) == 'manual'
    pool.external.add('late')
    assert not pool.begin('manual')
    pool.external.remove('late')
    pool.target = 4
    assert not pool.begin('manual')
    pool.target = 9
    for flag in ('fresh', 'all_gated'):
        setattr(pool, flag, False)
        assert not pool.begin('manual')
        setattr(pool, flag, True)
    pool.authority = 2
    assert not pool.begin('manual', 1) and not pool.begin('manual', 2)
    assert pool.grant_next(queue, 2) == 'manual' and pool.begin('manual', 2)
    pool.lose('manual')
    assert not pool.begin('manual', 2) and not pool.grant('auto', 2)
    assert not pool.finish('manual', 1) and pool.finish('manual', 2)
    assert pool.grant('auto', 2) and pool.begin('auto', 2)

    # One free slot after a handoff. A duplicate receipt cannot start new work.
    pool = SyntheticPool(target=2)
    assert pool.grant('manual') and pool.begin('manual')
    pool.lose('manual')
    pool.authority = 2
    assert pool.grant('manual', 2) and not pool.begin('manual', 2)
    assert pool.grant_next(queue, 2) == 'auto' and pool.begin('auto', 2)
    assert pool.rights['manual'] == 'unknown' and not pool.grant('extra', 2)
    assert pool.finish('manual', 2) and not pool.finish('manual', 2)
    assert pool.grant_next(queue, 2) is None

    # Lose a reservation before launch. Neither silence nor a new issuer
    # frees it. Only proof for the original grant lets the next ticket run.
    pool = SyntheticPool(target=2, hard_limit=1)
    assert pool.grant_next(queue) == 'manual'
    pool.lose('manual')
    pool = deepcopy(pool)
    unused = route(('manual', 1), True, True, False, False)
    pool.authority = None
    assert not pool.return_unused('manual', unused, None)
    pool.authority = 2
    assert not pool.return_unused('manual', unused, 1)
    newer = route(('manual', 2), True, True, False, False)
    assert not pool.return_unused('manual', newer, 2)
    for transfer, reported in ((None, False), (True, False), (False, None), (False, True)):
        uncertain = route(('manual', 1), True, True, transfer, reported)
        assert uncertain == ('unknown-reconcile', 1, ('manual', 1))
        assert not pool.return_unused('manual', uncertain, 2)
    assert pool.grant_next(queue, 2) is None
    pool.external.add('manual')
    assert not pool.return_unused('manual', unused, 2)
    pool.external.remove('manual')
    assert pool.return_unused('manual', unused, 2)
    assert not pool.return_unused('manual', unused, 2)
    assert pool.grant('manual', 2) and not pool.begin('manual', 2)
    assert pool.grant_next(queue, 2) == 'auto' and pool.begin('auto', 2)
    pool.lose('auto')
    after_start = route(('auto', 2), True, True, False, False)
    assert not pool.return_unused('auto', after_start, 2)
    assert pool.held() == {'auto'} and pool.finish('auto', 2)

    # Two lost replies under one issuer. One confirmed non-delivery frees only its own right.
    pool = SyntheticPool(target=2)
    for key in ('first', 'second'):
        assert pool.grant(key)
        pool.lose(key)
    pool.authority = 2
    proof = route(('first', 1), True, True, False, False)
    assert not pool.return_unused('first', 'proven-unused', 2)
    assert not pool.return_unused('second', proof, 2)
    assert pool.held() == {'first', 'second'} and not pool.grant('next', 2)
    assert pool.return_unused('first', proof, 2) and not pool.return_unused('first', proof, 2)
    assert pool.held() == {'second'} and not pool.begin('second', 2)
    assert pool.grant('next', 2) and not pool.grant('extra', 2)

    pool = SyntheticPool(target=2)
    pool.external.add('manual')
    assert choose(queue, [], pool.external, True, True, 2) == 'auto'
    assert pool.grant_next(queue) == 'auto' and pool.begin('auto')
    return peaks

def acceptance_replay(rates):
    pool = SyntheticPool(target=3, hard_limit=9)
    for key in 'abc':
        assert pool.grant(key) and pool.begin(key)
    pool.feedback(1, rates)
    assert pool.target == 4
    pool.authority = None
    pool.feedback(1, rates, rejection=('a', 1), issuer=None)
    pool.authority = 2
    pool.feedback(1, rates, rejection=('a', 1), issuer=1)
    pool.feedback(0, rates, rejection=('a', 1), issuer=2)
    pool.feedback(1, rates, rejection=('a', 2), issuer=2)

    # A neutral rate report and a disconnected worker's refusal can arrive in either order.
    for reports in permutations((None, ('a', 1))):
        disconnected = deepcopy(pool)
        assert disconnected.grant('d', 2) and disconnected.begin('d', 2)
        disconnected.lose('a')
        for report in reports:
            if report is not None:
                disconnected.feedback(2, rates, rejection=('a', 2), issuer=2)
                assert disconnected.target == 4
            disconnected.feedback(2, rates, rejection=report, issuer=2)
        assert disconnected.target == 3
        disconnected.feedback(2, rates, rejection=('a', 1), issuer=2)
        assert disconnected.target == 3 and disconnected.rights['a'] == 'unknown'
        assert disconnected.finish('b', 2) and not disconnected.grant('next', 2)
        assert disconnected.finish('a', 2) and disconnected.grant('next', 2)

    replacement = deepcopy(pool)
    assert replacement.finish('a', 2)
    assert replacement.grant('retry', 2) and replacement.begin('retry', 2)
    replacement.feedback(1, rates, rejection=('retry', 2), issuer=2)
    assert replacement.target == 4
    replacement.feedback(1, rates, rejection=('a', 1), issuer=2)
    assert replacement.target == 3 and replacement.actual == {'b', 'c', 'retry'}
    assert pool.target == 4
    pool.feedback(1, rates, rejection=('a', 1), issuer=2)
    assert pool.target == 3 and not pool.grant('d', 2)
    pool.feedback(1, rates, rejection=('a', 1), issuer=2)
    pool.feedback(1, rates, issuer=2)
    assert pool.target == 3

    # Negative first. Even at the new target, a replay cannot reopen growth.
    pool.feedback(2, rates, rejection=('a', 1), issuer=2)
    assert pool.target == 2 and pool.actual == set('abc')
    assert pool.finish('c', 2)
    pool.feedback(2, rates, issuer=2)
    assert pool.target == 2 and not pool.grant('d', 2)
    pool.feedback(3, rates, issuer=2)
    assert pool.target == 3 and pool.grant('d', 2)
    pool.feedback(3, rates, rejection=('a', 1), issuer=2)
    assert pool.target == 2 and pool.rights['d'] == 'reserved'
    assert not pool.grant('extra', 2) and not pool.begin('d', 2)

def measured_replay():
    # No rate table. Two independent queues of homogeneous useful jobs.
    # Each synthetic worker serves one job per ten minutes. Excess jobs
    # retain their rights across intervals. Only the simulator sees workers.
    pools = [SyntheticPool(target=1), SyntheticPool(target=1)]
    traces = [[], []]
    for hour in range(17):
        loads = [[], []]
        outcomes = [{}, {}]
        requests = [set(), set()]
        for tick in range(6):
            for index, pool in enumerate(pools):
                while pool.grant((index, len(pool.started))):
                    assert pool.begin((index, len(pool.started)))
                loads[index].append(len(pool.actual))
            for index, workers in enumerate((3, 9)):
                pool = pools[index]
                for key in sorted(pool.actual)[:workers]:
                    assert pool.finish(key)
                    # A lost request event leaves the result visible to Orche.
                    if not (index == 1 and hour == 5 and tick == 0 and not outcomes[index]):
                        requests[index].add(key)
                    outcomes[index][key] = not (index == 0 and hour == 6 and tick == 0)
        for index, pool in enumerate(pools):
            cohort = ('v2', 'review') if index == 0 and hour >= 11 else ('v1', 'build')
            count = sum(outcomes[index].values())
            traces[index].append((loads[index][0], count))
            if index == 0 and hour == 1:
                # The old issuer lost its last report. A later replay cannot
                # attribute all twelve completions to a single new hour.
                restored = deepcopy(pool)
                restored.authority = 2
                restored.observe(hour, cohort, loads[index], outcomes[index], requests[index])
                assert restored.window == 0
                for later in (hour + 1, hour + 2):
                    restored.observe(later, cohort, loads[index], outcomes[index],
                                     requests[index], issuer=2)
                    assert restored.target == 2 and not restored.sample
            if index == 0 and hour == 3:
                # Lose one launch while another is still reachable. Either can
                # receive a refusal, but a reservation has no result to reject.
                interrupted = deepcopy(pool)
                lost, = interrupted.actual
                assert interrupted.grant('peer') and interrupted.begin('peer')
                assert interrupted.grant('pending')
                interrupted.lose(lost)
                interrupted.authority = 2
                for rejected, order in product((lost, 'peer'), permutations(('measure', 'reject'))):
                    restored = deepcopy(interrupted)
                    for event in order:
                        if event == 'measure':
                            restored.observe(hour, cohort, loads[index], outcomes[index],
                                             requests[index], issuer=2)
                        else:
                            restored.feedback(hour, {}, rejection=('pending', 1), issuer=2)
                            restored.feedback(hour, {}, rejection=(rejected, 2), issuer=2)
                            assert restored.target == 4
                            restored.feedback(hour, {}, rejection=(rejected, 1), issuer=2)
                    assert restored.target == 3 and restored.next_observation == hour + 1
                    assert outcomes[index].items() <= restored.observed.items()
                    restored.feedback(hour, {}, rejection=(rejected, 1), issuer=2)
                    assert restored.target == 3 and restored.held() == {lost, 'peer', 'pending'}
                    assert not restored.grant('next', 2)
                    assert restored.finish(lost, 2) and restored.grant('next', 2)
                # The first plateau has 18 fresh results at both loads. An old
                # pair delivered again after handoff cannot make that 19.
                for repeated, expected in ((True, 3), (False, 4)):
                    restored = deepcopy(pool)
                    restored.authority = 2
                    replay = outcomes[index] | {(index, 0): repeated}
                    restored.observe(hour, cohort, loads[index], replay, set(replay), issuer=2)
                    assert restored.target == expected and restored.actual == pool.actual
                    assert (index, 0) not in dict(restored.sample)
            if index == 1 and hour == 5:
                # Lose a request, six results, or both sides of six pairs.
                # Replaying the missing evidence must not fill a new sample.
                full = outcomes[index]
                partial = dict(list(full.items())[:-6])
                for reported, seen in ((full, requests[index]), (partial, set(full)),
                                       (partial, set(partial))):
                    restored = deepcopy(pool)
                    restored.observe(hour, cohort, loads[index], reported, seen)
                    assert restored.target == 6 and not restored.sample
                    restored.authority = 2
                    restored.observe(hour + 1, cohort, loads[index], full, set(full), issuer=2)
                    assert restored.target == 6 and not restored.sample
            pool.observe(hour, cohort, loads[index], outcomes[index], requests[index])
            target = pool.target
            pool.observe(hour, cohort, loads[index], outcomes[index], requests[index])
            assert pool.target == target
            if index == 1 and hour == 5:
                assert len(requests[index]) == 35 and count == 36 and target == 6
    small, large = traces
    assert small[:5] == [(1, 6), (2, 12), (3, 18), (4, 18), (3, 18)]
    assert small[6:13] == [(3, 15), (2, 12), (3, 18), (4, 18), (3, 18), (3, 18), (2, 12)]
    assert [level for level, _ in large] == [1, 2, 3, 4, 5, 6, 6, 7, 8, 9, 10] + [9] * 6
    # Evaluate optima only within the final homogeneous cohort of each pool.
    for trace, pool, optimum in zip((small[11:], large), pools, (3, 9)):
        best = max(count for _, count in trace)
        assert pool.target == min(level for level, count in trace if count == best) == optimum
        assert trace[-2:] == [(optimum, best)] * 2
    return [trace[-1] for trace in traces]

def target_replay():
    # Historical reference minutes accepted per hour at matched loads.
    # The fixture knows each plateau. The pool uses only adjacent observations.
    small = {n: min(n, 3) for n in range(1, 13)}
    large = {n: min(n, 9) for n in range(1, 13)}

    # Offer the same demand to independent accounts in shared observation windows.
    baseline, first, second, limited = [], [], [], []
    runs = (
        (SyntheticPool(target=6, hard_limit=12), None, baseline),
        (SyntheticPool(target=6, hard_limit=12), small, first),
        (SyntheticPool(target=6, hard_limit=12), large, second),
        (SyntheticPool(target=6, hard_limit=5), large, limited),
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
    pool.feedback(3, large, rejection=('a', 1), issuer=2)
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
    print('measured (occupied, accepted/hour), 17 windows', measured_replay())
    return baseline, first, second

def timed_fault(winner, replicated):
    """Every worker mark below is a fixture observation independent of the grant journal."""
    pool = SyntheticPool(target=6)
    workers = set()
    starts = []
    trace = []

    def sample(t, event):
        held = pool.held()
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
    assert choose([background, human], managed, reports, True, True, 6) == 'manual'
    managed.append('C1')
    observed.add('C1')
    # Background work committed before the second manual request.
    waits = []
    for t in (1, 3):
        if t == 3:
            managed.remove('C1')
            observed.remove('C1')
        assert set(managed + reports) == observed
        if choose([human], managed, reports, True, True, 6):
            waits.append(t - 1)
    assert waits == [2]
    assert choose([(*human[:3], True)], managed, reports, True, True, 6) is None
    assert choose([human], managed, reports, False, True, 6) is None
    assert choose([human], managed, reports, True, False, 6) is None
    actual = observed | {'B3', 'B4'}
    assert adaptive(managed, reports + ['B3', 'B4'], 6) == (len(actual) - 6, 0) == (1, 0)
    return [0, *waits]
if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('run with assertions enabled')
    # Check missing authority below capacity so exhaustion cannot mask a grant.
    outage = SyntheticPool(target=6)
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
    assert choose(candidates, held, external, True, True, 6) == 'human'
    assert choose(candidates, held + [6], external, True, True, 6) is None
    assert choose(candidates, held, external, True, False, 6) is None
    assert choose(candidates, held, external, False, True, 6) is None
    assert adaptive(held, external + [6, 7], 6) == (1, 0)
    assert adaptive(held, external + [6], 6) == (0, 0)
    assert adaptive(held + [4], external, 6) == (0, 1)
    candidates[1] = ('human', True, True, True)
    assert choose(candidates, held, external, True, True, 6) == 'auto'
    grant = ('dispatch', 1)
    cases = [(0, 1, 0, 0), (1, 0, 0, 0), (1, 1, 0, 0), (1, 1, 1, 0), (1, 1, 1, 1)]
    assert [route(grant, *s) for s in cases] == [
        ('hold', 0, grant), ('hold', 0, grant), ('proven-unused', 1, grant),
        ('unknown-reconcile', 1, grant), ('ack-only', 1, grant)]
    print('manual and external 5, adaptive 3, dispatch cases 5')
    for host in ('A', 'B'):
        for majority in (False, True):
            rows = timed_fault(host, majority)
            print(host, 'majority' if majority else 'single', len(rows), 'observed peak', max((row[2] for row in rows)), 'held peak', max((row[3] for row in rows)))
    print('manual waits (s)', manual_trace())
    print('target 9, before/after recovery, no cap then cap 5', admission_replay())
    print('occupied per window, fixed and two feedback traces', target_replay())
