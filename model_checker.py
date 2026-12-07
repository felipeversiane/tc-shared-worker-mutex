#!/usr/bin/env python3
"""
Verificador exaustivo (BFS) do modelo formal SharedWorkerMutex.tla.

Implementa exatamente a mesma relacao de transicao de SharedWorkerMutex.tla
para verificar os invariantes TypeOK, MainNoOverlap e MutualExclusion:
    "Apenas um worker por vez deve acessar view[1] para escrita."
"""

from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

MAIN_STATES = {"work", "set_flag", "notify", "done"}
WORKER_STATES = {
    "idle",
    "observing",
    "blocked",
    "resetting",
    "writing",
    "restoring",
    "notifying",
    "done",
}

State = Tuple[int, int, str, Tuple[str, ...]]
Trace = List[Tuple[str, State]]


@dataclass
class VerificationResult:
    main_notify_all: bool
    workers: Tuple[str, ...]
    states_explored: int
    type_ok_holds: bool
    main_no_overlap_holds: bool
    mutual_exclusion_holds: bool
    violating_states_count: int
    deadlocks_count: int
    shortest_violation: Optional[Trace]


def next_states(
    state: State, workers: Tuple[str, ...], main_notify_all: bool
) -> List[Tuple[str, State]]:
    view0, view1, main_state, w_states = state
    transitions: List[Tuple[str, State]] = []

    # Acoes da thread principal (assyncjs/main14.2.js)
    if main_state == "work":
        transitions.append(("MainWork", (view0, view1 + 1, "set_flag", w_states)))
    elif main_state == "set_flag":
        transitions.append(("MainSetFlag", (1, view1, "notify", w_states)))
    elif main_state == "notify":
        blocked_idxs = [i for i, st in enumerate(w_states) if st == "blocked"]
        if main_notify_all:
            new_w = tuple("resetting" if st == "blocked" else st for st in w_states)
            transitions.append(("MainNotify(all)", (view0, view1, "done", new_w)))
        else:
            if not blocked_idxs:
                transitions.append(("MainNotify(none)", (view0, view1, "done", w_states)))
            else:
                for idx in blocked_idxs:
                    new_w = list(w_states)
                    new_w[idx] = "resetting"
                    transitions.append(
                        (
                            f"MainNotify({workers[idx]})",
                            (view0, view1, "done", tuple(new_w)),
                        )
                    )

    # Acoes de cada worker (assyncjs/worker14.2.js)
    for i, w in enumerate(workers):
        st = w_states[i]
        if st == "idle":
            new_w = list(w_states)
            new_w[i] = "observing"
            transitions.append((f"WorkerStart({w})", (view0, view1, main_state, tuple(new_w))))
        elif st == "observing":
            new_w = list(w_states)
            if view0 == 0:
                new_w[i] = "blocked"
                transitions.append(
                    (f"WorkerWaitBlock({w})", (view0, view1, main_state, tuple(new_w)))
                )
            else:
                new_w[i] = "resetting"
                transitions.append(
                    (f"WorkerWaitPass({w})", (view0, view1, main_state, tuple(new_w)))
                )
        elif st == "resetting":
            new_w = list(w_states)
            new_w[i] = "writing"
            transitions.append((f"WorkerResetFlag({w})", (0, view1, main_state, tuple(new_w))))
        elif st == "writing":
            new_w = list(w_states)
            new_w[i] = "restoring"
            transitions.append(
                (f"WorkerWrite({w})", (view0, view1 - 1, main_state, tuple(new_w)))
            )
        elif st == "restoring":
            new_w = list(w_states)
            new_w[i] = "notifying"
            transitions.append(
                (f"WorkerRestoreFlag({w})", (1, view1, main_state, tuple(new_w)))
            )
        elif st == "notifying":
            blocked_idxs = [j for j, bst in enumerate(w_states) if bst == "blocked"]
            if not blocked_idxs:
                new_w = list(w_states)
                new_w[i] = "done"
                transitions.append(
                    (f"WorkerNotify({w}, none)", (view0, view1, main_state, tuple(new_w)))
                )
            else:
                for j in blocked_idxs:
                    new_w = list(w_states)
                    new_w[i] = "done"
                    new_w[j] = "resetting"
                    transitions.append(
                        (
                            f"WorkerNotify({w}, {workers[j]})",
                            (view0, view1, main_state, tuple(new_w)),
                        )
                    )

    return transitions


def verify(workers: Tuple[str, ...], main_notify_all: bool) -> VerificationResult:
    init: State = (0, 0, "work", tuple("idle" for _ in workers))
    queue: deque[Tuple[State, Trace]] = deque([(init, [("Init", init)])])
    visited = {init}

    type_ok_holds = True
    main_no_overlap_holds = True
    violating_states_count = 0
    deadlocks_count = 0

    shortest_violation: Optional[Trace] = None

    while queue:
        state, trace = queue.popleft()
        view0, view1, main_state, w_states = state

        # TypeOK
        if not (
            view0 in (0, 1)
            and isinstance(view1, int)
            and main_state in MAIN_STATES
            and all(s in WORKER_STATES for s in w_states)
        ):
            type_ok_holds = False

        writers = [workers[i] for i, s in enumerate(w_states) if s == "writing"]

        # MainNoOverlap
        if main_state == "work" and writers:
            main_no_overlap_holds = False

        # MutualExclusion
        if len(writers) > 1:
            violating_states_count += 1
            if shortest_violation is None:
                shortest_violation = trace

        succs = next_states(state, workers, main_notify_all)
        if not succs:
            if not (main_state == "done" and all(s == "done" for s in w_states)):
                deadlocks_count += 1

        for action, nxt in succs:
            if nxt not in visited:
                visited.add(nxt)
                queue.append((nxt, trace + [(action, nxt)]))

    return VerificationResult(
        main_notify_all=main_notify_all,
        workers=workers,
        states_explored=len(visited),
        type_ok_holds=type_ok_holds,
        main_no_overlap_holds=main_no_overlap_holds,
        mutual_exclusion_holds=(violating_states_count == 0),
        violating_states_count=violating_states_count,
        deadlocks_count=deadlocks_count,
        shortest_violation=shortest_violation,
    )


def format_trace(trace: Trace, workers: Tuple[str, ...]) -> str:
    lines = []
    for step, (action, state) in enumerate(trace):
        view0, view1, main_state, w_states = state
        w_map: Dict[str, str] = dict(zip(workers, w_states))
        writers = [w for w, s in w_map.items() if s == "writing"]
        flag = "  <-- VIOLACAO DE MutualExclusion!" if len(writers) > 1 else ""
        lines.append(
            f"  Passo {step:2d} | {action:<24} | view0={view0} view1={view1:2d} "
            f"main={main_state:<8} wState={w_map}{flag}"
        )
    return "\n".join(lines)


def find_scenario_trace(
    workers: Tuple[str, ...],
    main_notify_all: bool,
    require_blocked_count: int = 0,
    require_wait_pass: bool = False,
    require_main_notify_nonempty: bool = False,
) -> Optional[Trace]:
    """Busca o menor traco de violacao que satisfaz um cenario especifico."""
    init: State = (0, 0, "work", tuple("idle" for _ in workers))
    # Inclui flags do cenario na chave de visitados para nao podar caminhos distintos
    init_flags = (0, False, False)  # (blocked_count, saw_wait_pass, saw_notify_nonempty)
    queue: deque[Tuple[State, Tuple[int, bool, bool], Trace]] = deque(
        [(init, init_flags, [("Init", init)])]
    )
    visited = {(init, init_flags)}

    while queue:
        state, flags, trace = queue.popleft()
        blocked_cnt, saw_pass, saw_notify = flags
        _, _, _, w_states = state
        writers = [workers[i] for i, s in enumerate(w_states) if s == "writing"]

        if (
            len(writers) > 1
            and blocked_cnt >= require_blocked_count
            and (not require_wait_pass or saw_pass)
            and (not require_main_notify_nonempty or saw_notify)
        ):
            return trace

        for action, nxt in next_states(state, workers, main_notify_all):
            nb = min(require_blocked_count, blocked_cnt + (1 if action.startswith("WorkerWaitBlock(") else 0))
            np = saw_pass or action.startswith("WorkerWaitPass(")
            nn = saw_notify or (
                action.startswith("MainNotify(")
                and action != "MainNotify(none)"
                and any(s == "blocked" for s in w_states)
            )
            nflags = (nb, np, nn)
            key = (nxt, nflags)
            if key not in visited:
                visited.add(key)
                queue.append((nxt, nflags, trace + [(action, nxt)]))

    return None


def main() -> None:
    workers = ("w1", "w2")

    for main_notify_all, label in [
        (True, "Codigo original: assyncjs/main14.2.js com Atomics.notify(view, 0) [count = +Infinity]"),
        (False, "Variante corrigida no main: Atomics.notify(view, 0, 1) [count = 1]"),
    ]:
        res = verify(workers, main_notify_all)
        print("=" * 95)
        print(f"CONFIGURACAO: {label}")
        print(f"Workers: {list(res.workers)} | MainNotifyAll: {res.main_notify_all}")
        print("-" * 95)
        print(f"Estados distintos explorados : {res.states_explored}")
        print(f"Deadlocks (trava permanente) : {res.deadlocks_count}")
        print(f"Invariante TypeOK            : {'OK' if res.type_ok_holds else 'VIOLADO'}")
        print(f"Invariante MainNoOverlap     : {'OK' if res.main_no_overlap_holds else 'VIOLADO'}")
        print(
            f"Invariante MutualExclusion   : "
            f"{'OK' if res.mutual_exclusion_holds else f'VIOLADO ({res.violating_states_count} estados violadores)'}"
        )

        if res.shortest_violation:
            print("\n[Contraexemplo A - Menor traco (passagem direta concorrente pelo Atomics.wait)]:")
            print(format_trace(res.shortest_violation, workers))

        if main_notify_all:
            mass_trace = find_scenario_trace(
                workers,
                main_notify_all=True,
                require_blocked_count=2,
                require_main_notify_nonempty=True,
            )
            if mass_trace:
                print("\n[Contraexemplo B - Despertar em massa via Atomics.notify(view, 0)]:")
                print(format_trace(mass_trace, workers))
        else:
            toctou_trace = find_scenario_trace(
                workers,
                main_notify_all=False,
                require_blocked_count=1,
                require_wait_pass=True,
                require_main_notify_nonempty=True,
            )
            if toctou_trace:
                print("\n[Contraexemplo C - Notificacao tardia (notify(view, 0, 1) acorda w2 mesmo com view0 = 0)]:")
                print(format_trace(toctou_trace, workers))

    print("=" * 95)
    print("CONCLUSAO: A propriedade 'Apenas um worker por vez deve acessar view[1] para escrita' E VIOLADA.")


if __name__ == "__main__":
    main()
