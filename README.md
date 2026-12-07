# Modelagem Formal e Verificação de Exclusão Mútua em Memória Compartilhada

**Instituição:** Instituto Federal de Goiás (IFG Goiás)  
**Disciplina:** Teoria da Computação — 2026/2  
**Aluno:** Felipe Fernandes Versiane  
**Professor:** Alessandro Rodrigues  

---

## Propriedade Verificada

> **“Apenas um worker por vez deve acessar `view[1]` para escrita.”**

**Resultado:** **VIOLADA.**  
A modelagem formal fiel à semântica ECMAScript de `Atomics.wait` e `Atomics.notify` (usando estados explícitos, sem tratá-los como mutex) comprova que múltiplos workers acessam `view[1]` simultaneamente para escrita em `assyncjs/main14.2.js` e `assyncjs/worker14.2.js`.

---

## Estrutura do Repositório

```text
.
├── assyncjs/
│   ├── ex14.2.html                            # Página de execução original
│   ├── main14.2.js                            # Thread principal (cria 9 workers e SharedArrayBuffer)
│   └── worker14.2.js                          # Código dos workers (wait/store/notify)
├── SharedWorkerMutex.tla                      # Especificação formal completa em TLA+
├── SharedWorkerMutex.cfg                      # Configuração do model checker TLC
├── model_checker.py                           # Verificador exaustivo (BFS) em Python 3
├── RELATORIO.md                               # Relatório técnico detalhado e contraexemplos
└── Apresentacao_Teoria_da_Computacao.pdf      # Apresentação em slides (11 slides, 16:9)
```

---

## Resumo dos Resultados (`Workers = {"w1", "w2"}`)

| Configuração | Estados distintos | `TypeOK` | `MainNoOverlap` | `MutualExclusion` |
|---|---:|---|---|---|
| Código original (`MainNotifyAll = TRUE`, `Atomics.notify(view, 0)`) | 151 | OK | OK | **VIOLADO** |
| Variante no main (`MainNotifyAll = FALSE`, `Atomics.notify(view, 0, 1)`) | 153 | OK | OK | **VIOLADO** |

Contraexemplos identificados:
1. **Passagem direta concorrente (8 passos):** após `view[0] := 1`, dois workers observam `view[0] ≠ 0` em `Atomics.wait(view, 0, 0)` e avançam antes de `Atomics.store(view, 0, 0)`.
2. **Despertar em massa (9 passos):** em `assyncjs/main14.2.js`, `Atomics.notify(view, 0)` omite o 3º parâmetro (`count = +∞`), acordando todos os workers bloqueados ao mesmo tempo.
3. **Notificação tardia (9 passos, mesmo com `MainNotifyAll = FALSE`):** `w1` passa direto e zera `view[0] := 0`, `w2` bloqueia em `view[0] = 0`, mas o `Atomics.notify(view, 0, 1)` pendente do `main` acorda `w2` sem reavaliar `view[0]`.

---

## Como Executar

### Verificador exaustivo local (Python 3)
```bash
python3 model_checker.py
```

### Model Checker TLA+ (TLC)
```bash
java -cp tla2tools.jar tlc2.TLC -config SharedWorkerMutex.cfg SharedWorkerMutex.tla
```

---

## Documentação e Apresentação

- **Slides (PDF):** [`Apresentacao_Teoria_da_Computacao.pdf`](./Apresentacao_Teoria_da_Computacao.pdf)
- **Relatório completo:** [`RELATORIO.md`](./RELATORIO.md)
- **Especificação TLA+:** [`SharedWorkerMutex.tla`](./SharedWorkerMutex.tla)
