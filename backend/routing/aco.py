"""GC-27: Ant Colony Optimisation crew route planner (written from scratch).

    from routing.aco import aco_route
    result = aco_route(graph, source_node, target_node)   # path, minutes, convergence

Settings from the plan: 20 ants, 100 iterations, alpha = 1, beta = 2, rho = 0.1.

Each ant starts at the fire station and walks the road/trail graph. At node i
it moves to an unvisited neighbour j with probability

    p_ij = tau_ij^alpha * eta_ij^beta / sum over allowed neighbours,   eta_ij = 1 / cost_ij

(cost = edge travel time in minutes). An ant that reaches a dead end steps
back (its visited set keeps it from looping). After every iteration all
pheromone evaporates, tau <- (1 - rho) tau, and good routes add 1 / L to the
edges they use (L = route time), so they get reinforced. Pheromone follows the MAX-MIN Ant System (Stuetzle and Hoos 2000):
it starts at its upper limit, stays between tau_min and tau_max, and only the
iteration-best route (every 5th iteration the best-so-far route) deposits
1 / L, which keeps the colony from settling on the first good route too early.
Each finished route is first shortened where a later node of the
route is also a direct neighbour of an earlier one (a cheap local search, the
usual "daemon action" in ACO).

Heuristic. With eta = 1 / edge cost alone (heuristic="edge", the textbook
form), the ants walk almost at random on a road network of ~15,000 junctions:
on the Margalla graph the routes were 57-386 % slower than Dijkstra after 100
iterations. The default (heuristic="goal") therefore also counts the time
still needed to reach the target, eta_ij = 1 / (cost_ij + h_j), where h_j is
the straight-line distance from j to the target at 60 km/h (never more than
the real remaining time). This is the A*-style heuristic used for ACO on road
networks; alpha, beta, rho, ants and iterations stay as planned.

Search area: ants only use nodes inside an ellipse whose foci are the station
and the target (sum of distances <= 1.3 x straight-line distance + 1.5 km).
This is the usual spatial pruning for road networks; it does not use Dijkstra.

`edge_cost` lets GC-28 swap in a time-dependent cost (fire proximity). With a
fire the detour may be long, so the search area is then twice the straight-line
distance plus 4 km.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random

from .road_graph import RoadGraph, haversine_m


@dataclass
class ACOResult:
    path: list
    minutes: float
    convergence: list            # best route time after each iteration
    iterations: int
    ants: int
    success_rate: float          # share of ants that reached the target


def corridor(graph: RoadGraph, source: int, target: int, factor: float = 1.3, slack_m: float = 1500.0) -> set:
    (la, oa), (lb, ob) = graph.pos[source], graph.pos[target]
    limit = factor * haversine_m(la, oa, lb, ob) + slack_m
    keep = set()
    for n, (lat, lon) in graph.pos.items():
        if haversine_m(lat, lon, la, oa) + haversine_m(lat, lon, lb, ob) <= limit:
            keep.add(n)
    return keep


def aco_route(graph: RoadGraph, source: int, target: int, n_ants: int = 20, iterations: int = 100,
              alpha: float = 1.0, beta: float = 2.0, rho: float = 0.1, seed: int = 0,
              edge_cost=None, max_steps: int = 5000, area: set | None = None,
              heuristic: str = "goal", goal_kmh: float = 60.0) -> ACOResult:
    """Best route found from source to target.

    edge_cost(u, edge, t_minutes) -> minutes; default is the static edge time.
    """
    rnd = random.Random(seed).random
    if source == target:
        return ACOResult([source], 0.0, [0.0] * iterations, iterations, n_ants, 1.0)
    if area is not None:
        allowed = set(area)
    elif edge_cost is not None:
        allowed = corridor(graph, source, target, factor=2.0, slack_m=4000.0)
    else:
        allowed = corridor(graph, source, target)
    allowed |= {source, target}
    cost_fn = edge_cost or (lambda u, e, t: e.minutes)
    if heuristic == "goal":
        tlat, tlon = graph.pos[target]
        h = {n: haversine_m(lat, lon, tlat, tlon) / 1000 / goal_kmh * 60
             for n, (lat, lon) in graph.pos.items() if n in allowed}
    elif heuristic == "edge":
        h = None
    else:
        raise ValueError("heuristic must be 'goal' or 'edge'")
    tau: dict[tuple[int, int], float] = {}
    # MAX-MIN Ant System (Stuetzle and Hoos 2000): pheromone starts at the upper limit and stays
    # between tau_min and tau_max, and only the best routes deposit, which keeps the ants exploring.
    greedy = _walk(graph, source, target, allowed, cost_fn, None, max_steps,
                   lambda w: max(range(len(w)), key=w.__getitem__), h)
    best_path, best_len = (greedy if greedy else (None, math.inf))
    if greedy and edge_cost is None:
        best_path, best_len = _shorten(graph, best_path, cost_fn, allowed)
    ref = best_len if math.isfinite(best_len) else 60.0
    tau_max = 1.0 / (rho * ref)
    tau_min = tau_max / (2.0 * max(len(allowed), 2) ** 0.5)
    untouched = tau_max                                  # pheromone on edges no ant has reinforced yet

    curve, arrived_total = [], 0
    for it in range(iterations):
        routes = []
        for _ant in range(n_ants):
            found = _walk(graph, source, target, allowed, cost_fn,
                          (tau, untouched, alpha, beta), max_steps, None, h, rnd)
            if found:
                routes.append(_shorten(graph, found[0], cost_fn, allowed) if edge_cost is None else found)
        arrived_total += len(routes)
        it_best = min(routes, key=lambda r: r[1]) if routes else None
        if it_best and it_best[1] < best_len:
            best_path, best_len = it_best
        tau_max = 1.0 / (rho * best_len) if math.isfinite(best_len) else tau_max
        tau_min = tau_max / (2.0 * max(len(allowed), 2) ** 0.5)
        for key in tau:                                   # evaporation
            tau[key] = max(tau[key] * (1.0 - rho), tau_min)
        untouched = max(untouched * (1.0 - rho), tau_min)
        # the iteration-best route deposits, and every 5th iteration the best-so-far route instead
        deposit = (best_path, best_len) if (it % 5 == 4 or it_best is None) else it_best
        if deposit[0]:
            for u, v in zip(deposit[0], deposit[0][1:]):
                tau[(u, v)] = min(tau.get((u, v), untouched) + 1.0 / deposit[1], tau_max)
        curve.append(best_len)
    return ACOResult(best_path or [], best_len, curve, iterations, n_ants, arrived_total / (iterations * n_ants))


def _walk(graph, source, target, allowed, cost_fn, pheromone, max_steps, pick, h=None, rnd=None):
    """One ant from source to target: (path, minutes), or None if it got stuck.

    pheromone = (tau dict, value for untouched edges, alpha, beta); None means
    the greedy ant used for tau0 (always the best-looking next edge).
    Plain Python on purpose: with 2-4 neighbours per junction it is several
    times faster than building NumPy arrays at every step.
    """
    path, times, visited, steps = [source], [0.0], {source}, 0
    while path and path[-1] != target and steps < max_steps:
        steps += 1
        u, t = path[-1], times[-1]
        cand, costs, weights = [], [], []
        for e in graph.adj[u]:
            v = e.to
            if v in visited or v not in allowed:
                continue
            c = cost_fn(u, e, t)
            c = c if c > 1e-6 else 1e-6
            eta = 1.0 / (c + h[v]) if h is not None else 1.0 / c
            if pheromone is None:
                w = eta
            else:
                tau, untouched, alpha, beta = pheromone
                tv = tau.get((u, v), untouched)
                w = (tv if alpha == 1.0 else tv ** alpha) * (eta * eta if beta == 2.0 else eta ** beta)
            cand.append(v)
            costs.append(c)
            weights.append(w)
        if not cand:                                       # dead end: step back
            path.pop()
            times.pop()
            continue
        if pheromone is None or rnd is None:
            k = pick(weights)
        else:
            x = rnd() * sum(weights)
            k, acc = 0, weights[0]
            while acc < x and k < len(weights) - 1:
                k += 1
                acc += weights[k]
        path.append(cand[k])
        times.append(t + costs[k])
        visited.add(cand[k])
    if path and path[-1] == target:
        return path, times[-1]
    return None


def _shorten(graph, path, cost_fn, allowed):
    """Local search on a finished route: jump ahead wherever an earlier node links straight to a later one."""
    pos = {n: i for i, n in enumerate(path)}
    out, i = [path[0]], 0
    while i < len(path) - 1:
        u = path[i]
        later = [(pos[e.to], e) for e in graph.adj[u] if e.to in pos and pos[e.to] > i + 1 and e.to in allowed]
        if later:
            # take the jump only if the direct edge is faster than the stretch of route it replaces
            j, e = max(later, key=lambda x: x[0])
            stretch = sum(graph.edge(a, b).minutes for a, b in zip(path[i:j], path[i + 1:j + 1]))
            if e.minutes < stretch:
                out.append(path[j])
                i = j
                continue
        out.append(path[i + 1])
        i += 1
    t = sum(cost_fn(a, graph.edge(a, b), 0.0) for a, b in zip(out, out[1:]))
    return out, t
