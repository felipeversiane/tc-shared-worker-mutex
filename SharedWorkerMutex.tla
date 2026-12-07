------------------------ MODULE SharedWorkerMutex ------------------------
(*
 * Modelagem formal em TLA+ do protocolo de sincronizacao entre thread
 * principal (assyncjs/main14.2.js) e multiplos workers (assyncjs/worker14.2.js)
 * usando SharedArrayBuffer, Atomics.store, Atomics.wait e Atomics.notify.
 *
 * Propriedade verificada:
 *   "Apenas um worker por vez deve acessar view[1] para escrita."
 *
 * Abstracao de iteracoes:
 *   Os lacos de escrita em view[1] (90000 iteracoes no main e 10000 em cada
 *   worker) sao abstraidos para um passo representativo de escrita. Essa
 *   abstracao preserva integralmente os interleavings de entrada concorrente
 *   na regiao de escrita sobre view[1], mantendo o espaco de estados finito.
 *
 * Semantica fiel de Atomics.wait / Atomics.notify:
 *   Atomics.wait e Atomics.notify NAO sao modelados como mutexes ou locks.
 *   Cada worker possui estados explicitos que separam observacao da condicao,
 *   bloqueio, retorno do wait / despertar, redefinicao de view[0], escrita em
 *   view[1], restauracao de view[0] e notificacao.
 *)

EXTENDS Integers, FiniteSets

CONSTANTS
    Workers,        \* Conjunto finito de workers (ex.: {"w1", "w2"})
    MainNotifyAll   \* TRUE: modela Atomics.notify(view, 0) de main14.2.js (count = +Infinity)
                    \* FALSE: modela a variante Atomics.notify(view, 0, 1) (acorda ate 1)

ASSUME
    /\ Workers # {}
    /\ IsFiniteSet(Workers)
    /\ MainNotifyAll \in BOOLEAN

VARIABLES
    view0,      \* view[0]: variavel de sincronizacao em {0, 1}
    view1,      \* view[1]: contador compartilhado
    mainState,  \* estado atual da thread principal (main14.2.js)
    wState      \* estado atual de cada worker (worker14.2.js)

vars == <<view0, view1, mainState, wState>>

MainStates == {"work", "set_flag", "notify", "done"}

(*
 * Estados explicitos de cada worker:
 *   "idle"      : worker recebeu o buffer, ainda nao tentou avancar
 *   "observing" : prestes a avaliar a condicao em Atomics.wait(view, 0, 0)
 *   "blocked"   : suspenso em Atomics.wait pois observou view[0] = 0
 *   "resetting" : apos retorno do wait (ou despertar), antes de Atomics.store(view, 0, 0)
 *   "writing"   : acessando view[1] para escrita (view[1] = view[1] - 1)
 *   "restoring" : prestes a restaurar view[0] = 1 via Atomics.store(view, 0, 1)
 *   "notifying" : prestes a executar Atomics.notify(view, 0, 1)
 *   "done"      : execucao concluida
 *)
WorkerStates ==
    {"idle", "observing", "blocked", "resetting",
     "writing", "restoring", "notifying", "done"}

TypeOK ==
    /\ view0 \in {0, 1}
    /\ view1 \in Int
    /\ mainState \in MainStates
    /\ wState \in [Workers -> WorkerStates]

\* Estado inicial apos Atomics.store(view, 0, 0) e postMessage(buffer) (main14.2.js:16-25)
Init ==
    /\ view0 = 0
    /\ view1 = 0
    /\ mainState = "work"
    /\ wState = [w \in Workers |-> "idle"]

----------------------------------------------------------------------------
\* Acoes da thread principal (assyncjs/main14.2.js)

\* Linhas 26-30: laco que incrementa view[1]
MainWork ==
    /\ mainState = "work"
    /\ view1' = view1 + 1
    /\ mainState' = "set_flag"
    /\ UNCHANGED <<view0, wState>>

\* Linha 31: Atomics.store(view, 0, 1)
MainSetFlag ==
    /\ mainState = "set_flag"
    /\ view0' = 1
    /\ mainState' = "notify"
    /\ UNCHANGED <<view1, wState>>

\* Linha 32: Atomics.notify(view, 0)
\* Sem o 3o argumento, ECMAScript define count = +Infinity (acorda todos os bloqueados).
MainNotify ==
    /\ mainState = "notify"
    /\ mainState' = "done"
    /\ LET Blocked == {b \in Workers : wState[b] = "blocked"}
       IN IF MainNotifyAll
          THEN wState' = [w \in Workers |->
                            IF wState[w] = "blocked" THEN "resetting" ELSE wState[w]]
          ELSE IF Blocked = {}
               THEN UNCHANGED wState
               ELSE \E target \in Blocked :
                       wState' = [wState EXCEPT ![target] = "resetting"]
    /\ UNCHANGED <<view0, view1>>

----------------------------------------------------------------------------
\* Acoes de cada worker w (assyncjs/worker14.2.js)

\* Entrada em self.onmessage: worker passa a tentar avancar
WorkerStart(w) ==
    /\ wState[w] = "idle"
    /\ wState' = [wState EXCEPT ![w] = "observing"]
    /\ UNCHANGED <<view0, view1, mainState>>

\* Linha 4: Atomics.wait(view, 0, 0) quando view[0] = 0 -> bloqueia
WorkerWaitBlock(w) ==
    /\ wState[w] = "observing"
    /\ view0 = 0
    /\ wState' = [wState EXCEPT ![w] = "blocked"]
    /\ UNCHANGED <<view0, view1, mainState>>

\* Linha 4: Atomics.wait(view, 0, 0) quando view[0] # 0 -> retorna imediatamente sem bloquear
WorkerWaitPass(w) ==
    /\ wState[w] = "observing"
    /\ view0 # 0
    /\ wState' = [wState EXCEPT ![w] = "resetting"]
    /\ UNCHANGED <<view0, view1, mainState>>

\* Linha 5: Atomics.store(view, 0, 0) -> passo separado do wait; nao garante exclusividade
WorkerResetFlag(w) ==
    /\ wState[w] = "resetting"
    /\ view0' = 0
    /\ wState' = [wState EXCEPT ![w] = "writing"]
    /\ UNCHANGED <<view1, mainState>>

\* Linhas 8-11: escrita em view[1] (view[1] = view[1] - 1)
WorkerWrite(w) ==
    /\ wState[w] = "writing"
    /\ view1' = view1 - 1
    /\ wState' = [wState EXCEPT ![w] = "restoring"]
    /\ UNCHANGED <<view0, mainState>>

\* Linha 12: Atomics.store(view, 0, 1)
WorkerRestoreFlag(w) ==
    /\ wState[w] = "restoring"
    /\ view0' = 1
    /\ wState' = [wState EXCEPT ![w] = "notifying"]
    /\ UNCHANGED <<view1, mainState>>

\* Linha 13: Atomics.notify(view, 0, 1) -> acorda nao deterministicamente ate 1 worker bloqueado
WorkerNotify(w) ==
    /\ wState[w] = "notifying"
    /\ LET Blocked == {b \in Workers : wState[b] = "blocked"}
       IN IF Blocked = {}
          THEN wState' = [wState EXCEPT ![w] = "done"]
          ELSE \E target \in Blocked :
                  wState' = [wState EXCEPT ![w] = "done", ![target] = "resetting"]
    /\ UNCHANGED <<view0, view1, mainState>>

----------------------------------------------------------------------------
\* Estado de termino normal (evita falso deadlock no TLC quando todos concluem)
Terminating ==
    /\ mainState = "done"
    /\ \A w \in Workers : wState[w] = "done"
    /\ UNCHANGED vars

Next ==
    \/ MainWork
    \/ MainSetFlag
    \/ MainNotify
    \/ \E w \in Workers :
        \/ WorkerStart(w)
        \/ WorkerWaitBlock(w)
        \/ WorkerWaitPass(w)
        \/ WorkerResetFlag(w)
        \/ WorkerWrite(w)
        \/ WorkerRestoreFlag(w)
        \/ WorkerNotify(w)
    \/ Terminating

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
\* Propriedades de Seguranca (Invariantes)

Writers == {w \in Workers : wState[w] = "writing"}

\* Propriedade principal:
\* "Apenas um worker por vez deve acessar view[1] para escrita."
MutualExclusion ==
    Cardinality(Writers) <= 1

\* Formulacao equivalente em logica de primeira ordem:
MutualExclusionFO ==
    \A w1, w2 \in Workers :
        (wState[w1] = "writing" /\ wState[w2] = "writing") => w1 = w2

\* Propriedade auxiliar: a thread principal nao concorre com workers em view[1]
MainNoOverlap ==
    (mainState = "work") => (Writers = {})

============================================================================
