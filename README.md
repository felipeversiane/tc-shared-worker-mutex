# Modelagem Formal e Verificação de Exclusão Mútua em Memória Compartilhada

| Campo | Informação |
|---|---|
| **Instituição** | Instituto Federal de Goiás (IFG Goiás) |
| **Disciplina** | Teoria da Computação — 2026/2 |
| **Aluno** | Felipe Fernandes Versiane |
| **Professor** | Alessandro Rodrigues |
| **Artefatos Principais** | [`SharedWorkerMutex.tla`](./SharedWorkerMutex.tla) · [`SharedWorkerMutex.cfg`](./SharedWorkerMutex.cfg) · [`model_checker.py`](./model_checker.py) · [`RELATORIO.md`](./RELATORIO.md) · [`Apresentacao_Teoria_da_Computacao.pdf`](./Apresentacao_Teoria_da_Computacao.pdf) |

---

## 1. Propriedade Verificada e Veredito

> **Propriedade:** *"Apenas um worker por vez deve acessar `view[1]` para escrita."*

**Veredito:** **VIOLADA.**

A especificação formal em **TLA+** e a verificação exaustiva do espaço de estados comprovam que o código original em [`assyncjs/main14.2.js`](./assyncjs/main14.2.js) e [`assyncjs/worker14.2.js`](./assyncjs/worker14.2.js) **não garante exclusão mútua** sobre a escrita em `view[1]`. Múltiplos workers podem entrar simultaneamente na região de escrita por três causas independentes:

1. **Despertar em massa no `main14.2.js` (linha 32):** `Atomics.notify(view, 0)` omite o 3º argumento (`count`), que pela especificação ECMAScript assume `+Infinity`, acordando todos os workers bloqueados ao mesmo tempo.
2. **Janela TOCTOU (*Time-of-Check to Time-of-Use*) no `worker14.2.js` (linhas 4–5):** `Atomics.wait(view, 0, 0)` e `Atomics.store(view, 0, 0)` ocorrem em passos separados. Enquanto `view[0] === 1`, dois ou mais workers passam direto pelo `wait` antes de qualquer um redefinir `view[0]` para `0`.
3. **Notificação tardia (mesmo corrigindo o `main` para `Atomics.notify(view, 0, 1)`):** `Atomics.notify` acorda um worker bloqueado **sem reavaliar `view[0]`**. Um worker que bloqueou legitimamente com `view[0] === 0` pode ser acordado por uma notificação pendente enquanto outro worker já está escrevendo em `view[1]`.

---

## 2. Análise do Código-Fonte Original

O sistema utiliza um `SharedArrayBuffer` compartilhado entre a thread principal e **9 Web Workers** através de uma visão `Int32Array` (`view`):

- **`view[0]`** — variável de sincronização (inicializada com `0` em `main14.2.js:16`).
- **`view[1]`** — contador compartilhado (incrementado 90.000 vezes pela thread principal e decrementado 10.000 vezes por cada um dos 9 workers).

### Trechos críticos

**[`assyncjs/main14.2.js`](./assyncjs/main14.2.js):**
```js
Atomics.store(view, 0, 0);     // L16: sinaliza espera aos workers
// L17-25: postMessage(buffer) para os 9 workers

let x = 90000;                 // L26-30: incrementa view[1] (sem concorrência: view[0] === 0)
while (x > 0) {
    view[1] = view[1] + 1;
    x--;
}

Atomics.store(view, 0, 1);     // L31: libera sinal view[0] = 1
Atomics.notify(view, 0);       // L32: count omitido => +Infinity (acorda TODOS os bloqueados)
```

**[`assyncjs/worker14.2.js`](./assyncjs/worker14.2.js):**
```js
self.onmessage = ({ data: buffer }) => {
    const view = new Int32Array(buffer);
    Atomics.wait(view, 0, 0);   // L4: só bloqueia se view[0] === 0; se view[0] === 1, retorna imediatamente
    Atomics.store(view, 0, 0);  // L5: passo SEPARADO do wait (não adquire posse atomicamente)

    let x = 10000;
    while (x > 0) {
        view[1] = view[1] - 1;  // L9: escrita concorrente (read-modify-write não-atômico)
        x--;
    }

    Atomics.store(view, 0, 1);  // L12: restaura view[0] = 1
    Atomics.notify(view, 0, 1); // L13: acorda até 1 worker bloqueado
};
```

---

## 3. Semântica Formal de `Atomics.wait` e `Atomics.notify`

Um erro comum ao modelar código concorrente em JavaScript é tratar `Atomics.wait` e `Atomics.notify` como primitivas de exclusão mútua (*mutexes*). Pela especificação **ECMAScript**:

- **`Atomics.wait(A, i, v)`** avalia atomicamente `A[i] === v`. Se verdadeiro, suspende o agente; se falso, retorna imediatamente (`"not-equal"`). Não registra posse nem modifica `A[i]`.
- **`Atomics.notify(A, i, n)`** desperta não deterministicamente até `n` agentes suspensos em `(A, i)` (ou todos, se `n` for omitido). Não transfere posse, não garante ordem de execução e **não recheca** o valor atual de `A[i]`.

| Aspecto | Modelagem Equivocada (como Mutex) | Modelagem Fiel (Estados Explícitos — Adotada) |
|---|---|---|
| **Estados do worker** | Apenas *"antes do lock"* e *"na região crítica"* | `idle`, `observing`, `blocked`, `resetting`, `writing`, `restoring`, `notifying`, `done` |
| **Retorno do `wait`** | Assume entrada exclusiva em `view[1]` | Passa para `resetting` — ainda precisa executar `Atomics.store(view, 0, 0)` em passo separado |
| **Efeito do `notify`** | Assume transferência atômica de posse para 1 worker | Move agente(s) de `blocked` para `resetting`, sem garantir exclusividade nem rechecar `view[0]` |
| **Resultado no Model Checker** | **Falso positivo** (prova segurança inexistente) | **Fiel ao código real** (revela corridas e violações reais) |

---

## 4. Arquitetura do Modelo Formal ([`SharedWorkerMutex.tla`](./SharedWorkerMutex.tla))

### Diagrama de Estados Explícitos

```mermaid
stateDiagram-v2
    direction LR
    [*] --> idle
    idle --> observing : WorkerStart(w)
    observing --> blocked : WorkerWaitBlock [view0 = 0]
    observing --> resetting : WorkerWaitPass [view0 ≠ 0]
    blocked --> resetting : MainNotify / WorkerNotify
    resetting --> writing : WorkerResetFlag [view0' = 0]
    writing --> restoring : WorkerWrite [view1' = view1 - 1]
    restoring --> notifying : WorkerRestoreFlag [view0' = 1]
    notifying --> done : WorkerNotify [acorda até 1]
    done --> [*]
```

### Variáveis de Estado

| Variável | Domínio | Significado |
|---|---|---|
| `view0` | `{0, 1}` | Flag de sincronização (`view[0]`) |
| `view1` | `Int` | Contador compartilhado (`view[1]`) |
| `mainState` | `{"work", "set_flag", "notify", "done"}` | Estado atual da thread principal (`main14.2.js`) |
| `wState` | `[Workers -> WorkerStates]` | Estado explícito atual de cada worker (`worker14.2.js`) |

### Mapeamento dos Estados de Cada Worker (`wState[w]`)

| Estado | Correspondência em `worker14.2.js` | Descrição |
|---|---|---|
| `"idle"` | Antes de `onmessage` executar | Worker criado/recebeu o buffer, ainda não tentou avançar |
| `"observing"` | Entrada de `Atomics.wait(view, 0, 0)` (L4) | Prestes a avaliar a condição `view[0] === 0` |
| `"blocked"` | Suspenso em `Atomics.wait` (L4) | Bloqueado pois observou `view[0] === 0` |
| `"resetting"` | Entre L4 e `Atomics.store(view, 0, 0)` (L5) | Retornou do `wait` ou foi acordado, ainda sem zerar `view[0]` |
| `"writing"` | Laço `view[1] = view[1] - 1` (L8–L11) | **Acessando `view[1]` para escrita (alvo do invariante)** |
| `"restoring"` | Antes de `Atomics.store(view, 0, 1)` (L12) | Prestes a restaurar o sinal em `view[0]` |
| `"notifying"` | Antes de `Atomics.notify(view, 0, 1)` (L13) | Prestes a acordar até 1 worker bloqueado |
| `"done"` | Fim do handler `onmessage` | Execução concluída |

### Decisões de Abstração e Parametrização

- **Abstração de iterações:** os laços de 90.000 iterações (`main`) e 10.000 iterações (cada `worker`) são abstraídos em **1 passo representativo de escrita** (`MainWork` e `WorkerWrite`). Isso mantém o espaço de estados finito e preserva 100% da alcançabilidade de acessos concorrentes ao estado `"writing"`.
- **Redução para `Workers = {"w1", "w2"}`:** para refutar um invariante de segurança universal (`□ MutualExclusion`), basta um contraexemplo. Se a exclusão mútua falha para 2 workers, ela automaticamente falha para os 9 workers originais (qualquer $N \ge 2$).
- **Parâmetro `MainNotifyAll`:** em [`SharedWorkerMutex.cfg`](./SharedWorkerMutex.cfg), `MainNotifyAll = TRUE` modela fielmente `Atomics.notify(view, 0)` (`count = +Infinity`). Alterando para `FALSE`, o mesmo modelo verifica a hipótese de corrigir apenas `main14.2.js` para `Atomics.notify(view, 0, 1)`.
- **Ação `Terminating`:** quando `main` e todos os workers atingem `"done"`, permite *stuttering* (`UNCHANGED vars`), evitando falsos deadlocks no TLC sem mascarar travamentos reais de workers em `"blocked"`.

---

## 5. Propriedades Formalizadas em TLA+

```tla
Writers == {w \in Workers : wState[w] = "writing"}

\* Propriedade principal:
\* "Apenas um worker por vez deve acessar view[1] para escrita."
MutualExclusion ==
    Cardinality(Writers) <= 1

\* Formulação equivalente em lógica de primeira ordem:
MutualExclusionFO ==
    \A w1, w2 \in Workers :
        (wState[w1] = "writing" /\ wState[w2] = "writing") => w1 = w2

\* Propriedade auxiliar: a thread principal não escreve concorrentemente com workers
MainNoOverlap ==
    (mainState = "work") => (Writers = {})
```

---

## 6. Resultados da Verificação Exaustiva e Contraexemplos

A busca exaustiva em largura (BFS) sobre todo o espaço de estados de `SharedWorkerMutex.tla` (implementada em [`model_checker.py`](./model_checker.py) com exatamente a mesma relação de transição do TLA+) produziu:

| Configuração (`Workers = {"w1", "w2"}`) | Estados distintos | Deadlocks | `TypeOK` | `MainNoOverlap` | `MutualExclusion` |
|---|---:|---:|---|---|---|
| **Código original** (`MainNotifyAll = TRUE`, `Atomics.notify(view, 0)`) | 151 | 0 | OK | OK | **VIOLADO** |
| **Variante no main** (`MainNotifyAll = FALSE`, `Atomics.notify(view, 0, 1)`) | 153 | 0 | OK | OK | **VIOLADO** |

> `MainNoOverlap` é satisfeito em 100% dos estados: enquanto `main` incrementa `view[1]`, `view[0]` vale `0` e nenhuma notificação ocorreu, logo nenhum worker entra em `"writing"`. A violação ocorre exclusivamente **entre os próprios workers**.

### Contraexemplo A — Passagem direta concorrente pelo `Atomics.wait` (8 passos)
*Ocorre em ambas as configurações (`MainNotifyAll = TRUE` e `FALSE`), sem nenhum worker chegar a bloquear:*

| Passo | Ação | `view0` | `view1` | `mainState` | `wState["w1"]` | `wState["w2"]` |
|---:|---|---:|---:|---|---|---|
| 0 | `Init` | 0 | 0 | `work` | `idle` | `idle` |
| 1 | `MainWork` | 0 | 1 | `set_flag` | `idle` | `idle` |
| 2 | `MainSetFlag` | 1 | 1 | `notify` | `idle` | `idle` |
| 3 | `WorkerStart(w1)` | 1 | 1 | `notify` | `observing` | `idle` |
| 4 | `WorkerWaitPass(w1)` | 1 | 1 | `notify` | `resetting` | `idle` |
| 5 | `WorkerStart(w2)` | 1 | 1 | `notify` | `resetting` | `observing` |
| 6 | `WorkerWaitPass(w2)` | 1 | 1 | `notify` | `resetting` | `resetting` |
| 7 | `WorkerResetFlag(w1)` | 0 | 1 | `notify` | **`writing`** | `resetting` |
| **8** | **`WorkerResetFlag(w2)`** | **0** | **1** | **`notify`** | **`writing`** | **`writing` (VIOLAÇÃO)** |

### Contraexemplo B — Despertar em massa via `Atomics.notify(view, 0)` (9 passos)
*Ocorre no código original (`MainNotifyAll = TRUE`) mesmo quando todos os workers bloqueiam antes de `main` liberar `view[0]`:*

| Passo | Ação | `view0` | `view1` | `mainState` | `wState["w1"]` | `wState["w2"]` |
|---:|---|---:|---:|---|---|---|
| 0 | `Init` | 0 | 0 | `work` | `idle` | `idle` |
| 1 | `MainWork` | 0 | 1 | `set_flag` | `idle` | `idle` |
| 2 | `WorkerStart(w1)` | 0 | 1 | `set_flag` | `observing` | `idle` |
| 3 | `WorkerWaitBlock(w1)` | 0 | 1 | `set_flag` | `blocked` | `idle` |
| 4 | `WorkerStart(w2)` | 0 | 1 | `set_flag` | `blocked` | `observing` |
| 5 | `WorkerWaitBlock(w2)` | 0 | 1 | `set_flag` | `blocked` | `blocked` |
| 6 | `MainSetFlag` | 1 | 1 | `notify` | `blocked` | `blocked` |
| 7 | `MainNotify(all)` | 1 | 1 | `done` | `resetting` | `resetting` |
| 8 | `WorkerResetFlag(w1)` | 0 | 1 | `done` | **`writing`** | `resetting` |
| **9** | **`WorkerResetFlag(w2)`** | **0** | **1** | **`done`** | **`writing`** | **`writing` (VIOLAÇÃO)** |

### Contraexemplo C — Notificação tardia mesmo com `Atomics.notify(view, 0, 1)` (9 passos)
*Ocorre na variante `MainNotifyAll = FALSE`, provando que corrigir apenas o `count` no `main` não resolve:*

| Passo | Ação | `view0` | `view1` | `mainState` | `wState["w1"]` | `wState["w2"]` |
|---:|---|---:|---:|---|---|---|
| 0 | `Init` | 0 | 0 | `work` | `idle` | `idle` |
| 1 | `MainWork` | 0 | 1 | `set_flag` | `idle` | `idle` |
| 2 | `MainSetFlag` | 1 | 1 | `notify` | `idle` | `idle` |
| 3 | `WorkerStart(w1)` | 1 | 1 | `notify` | `observing` | `idle` |
| 4 | `WorkerWaitPass(w1)` | 1 | 1 | `notify` | `resetting` | `idle` |
| 5 | `WorkerResetFlag(w1)` | 0 | 1 | `notify` | **`writing`** | `idle` |
| 6 | `WorkerStart(w2)` | 0 | 1 | `notify` | **`writing`** | `observing` |
| 7 | `WorkerWaitBlock(w2)` | 0 | 1 | `notify` | **`writing`** | `blocked` |
| 8 | `MainNotify(w2)` | 0 | 1 | `done` | **`writing`** | `resetting` |
| **9** | **`WorkerResetFlag(w2)`** | **0** | **1** | **`done`** | **`writing`** | **`writing` (VIOLAÇÃO)** |

> No passo 8, `w1` já havia zerado `view[0] := 0` e estava em `writing`, e `w2` havia bloqueado corretamente. Ainda assim, a chamada pendente `Atomics.notify(view, 0, 1)` acorda `w2` incondicionalmente (pois `notify` não recheca `view[0]`), colocando ambos em `writing`.

---

## 7. Causa Raiz e Correção Proposta

Para implementar exclusão mútua real sobre `SharedArrayBuffer`, o worker deve testar e adquirir o lock em uma **única operação atômica *read-modify-write*** (`Atomics.compareExchange`) dentro de um laço `while`, garantindo reteste obrigatório após qualquer despertar:

```js
// Convenção: view[0] === 1 (livre) | view[0] === 0 (ocupado)
while (Atomics.compareExchange(view, 0, 1, 0) !== 1) {
    Atomics.wait(view, 0, 0);
}

// Região crítica protegida: no máximo 1 worker por vez acessa view[1]
let x = 10000;
while (x > 0) {
    view[1] = view[1] - 1;
    x--;
}

// Liberação do lock e notificação de 1 candidato
Atomics.store(view, 0, 1);
Atomics.notify(view, 0, 1);
```

Por que essa correção elimina todos os contraexemplos:
- **Contraexemplo A:** se dois workers disputam `view[0] === 1`, apenas um vence o `compareExchange(view, 0, 1, 0)`; o outro recebe `0` e entra em `Atomics.wait`.
- **Contraexemplos B e C:** mesmo após despertar em massa ou notificação tardia, o laço `while` força cada worker acordado a reexecutar `compareExchange`; se `view[0] === 0`, ele volta a bloquear sem entrar na escrita.
- **Integridade de `view[1]`:** ao serializar o laço de decremento, elimina também os *lost updates* no `view[1] = view[1] - 1` não-atômico, assegurando resultado final `0` (`90000 - 9 × 10000`).

---

## 8. Estrutura do Repositório

```text
.
├── assyncjs/
│   ├── ex14.2.html                            # Página HTML original
│   ├── main14.2.js                            # Thread principal (criação dos 9 workers e SharedArrayBuffer)
│   └── worker14.2.js                          # Código original dos workers
├── SharedWorkerMutex.tla                      # Especificação formal em TLA+
├── SharedWorkerMutex.cfg                      # Arquivo de configuração para o TLC
├── model_checker.py                           # Verificador exaustivo (BFS) em Python 3
├── RELATORIO.md                               # Relatório técnico completo
├── Apresentacao_Teoria_da_Computacao.pdf      # Apresentação em slides (11 slides, 16:9)
└── README.md                                  # Documentação geral do repositório
```

---

## 9. Como Executar e Reproduzir

### 1. Verificador exaustivo local (Python 3 — sem dependências externas)
```bash
python3 model_checker.py
```

### 2. Model Checker oficial TLA+ (TLC)
Via linha de comando (com Java + `tla2tools.jar`) ou pela extensão **TLA+** no VS Code / **TLA+ Toolbox**:
```bash
java -cp tla2tools.jar tlc2.TLC -config SharedWorkerMutex.cfg SharedWorkerMutex.tla
```

Para verificar também a variante com `Atomics.notify(view, 0, 1)` no `main`, altere `MainNotifyAll = FALSE` em [`SharedWorkerMutex.cfg`](./SharedWorkerMutex.cfg) e execute novamente.
