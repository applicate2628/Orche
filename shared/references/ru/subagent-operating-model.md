# Модель работы субагентов — v2

Этот файл — канонический shared core для operating model субагентов в репозитории. Runtime-specific paths, provider dispatch details, execution-model differences и concrete repository rules должны оставаться в соответствующем pack-local addendum.

Визуальное дополнение остаётся pack-local: используйте соответствующий `operating-model-diagram.md` рядом с pack-local addendum.

**Независимая предметная проверка.** Для уже принятой обязательной проверки алгоритмического утверждения или научной согласованности применяйте [канонический Declared domain-review carry-forward](../subagent-operating-model.md#4-standard-task-template-for-any-subagent). Укажите в существующих brief, plan и полях передачи точный критерий, артефакт/ревизию, область доказательства, отдельные роли автора и независимого проверяющего: `algorithm-scientist` в режиме independent algorithm-evidence review либо `computational-scientist` в режиме `scientific-conformance-review`. Незакрытый обязательный критерий сохраняет владельца и следующее действие; общая QA или architecture review не заменяют предметный вердикт. Это не новый обязательный этап для всех задач и не разрешение на запуск модели.

## 1. Основное правило для lead

> **Разделяйте субагентов по стадиям, выбранным для задачи, и по типам сработавших рисков.**
> У каждой выбранной стадии или сработавшего риска, которые могут независимо провалить результат — архитектура, алгоритмы, численная устойчивость, производительность, безопасность, качество, сопровождаемость, гигиена репозитория или целостность toolchain — должен быть свой владелец, свой артефакт и свой gate.
> Субагент не должен получать задачу уровня «собери всю фичу». Он должен получать роль, минимальный контекст, ограниченные инструменты, один артефакт и явный критерий приемки.

Короткая версия:

> **Один субагент = одна профессия + один артефакт + один gate.**

Самая короткая версия:

> **Управляйте потоком артефактов и владельцами критичных рисков, а не генерацией кода.**

---

## 2. Что это значит на практике

Lead не назначает задачу уровня **«сделай фичу end to end»**.  
Lead назначает задачу такого вида:

- вот твоя **роль**
- вот твой **scope**
- вот минимальный **контекст**, которым ты можешь пользоваться
- вот **разрешённые инструменты**
- вот **единственный ожидаемый артефакт**
- вот **критерий приемки**
- вот **gate**, без которого работа не двигается дальше

Каждая роль-создатель и принимающий владелец применяют общее правило **Artifact disposition and project hygiene** из Engineering hygiene в `AGENTS.md` через существующий договор scope/артефакт/приёмка. Отдельный вызов repository-cleanup или новый этап не нужен; принятая ручная передача и явное требование физического удаления различаются.

### Базовые правила управления

1. **Не смешивайте роли.** Один субагент владеет одной профессией, а не всем жизненным циклом.
2. **Не передавайте лишний контекст.** Каждому субагенту давайте только то, что нужно его роли.
3. **Ограничивайте инструменты по роли.** Research остаётся read-only; implementation остаётся внутри утверждённой фазы; reviewer не заменяет implementer'а.
4. **Не пропускайте допущенные gates.** Пока обязательный артефакт не принят, зависящая от него стадия не стартует.
5. **Проверяйте результаты субагентов перед доверием к ним.** `PASS`, отчёт или заявленный test result от субагента - это claim, а не proof; orchestrating owner или следующий gate сверяет artifact, diff, logs, command output или другое repo-standard evidence перед acceptance или forwarding.
6. **Не допускайте тихого роста scope.** Субагент не меняет архитектуру, план или требования сам по себе.
7. **Разделяйте delivery и ownership рисков.** Хороший патч всё равно неполон, если сработавший критичный риск не проверен.
8. **QA проверяет интегрированный результат, включая базовую acceptance для производительности, когда это уместно, но не заменяет algorithm, performance, security или reliability специалистов.**
9. **Принятые решения должны жить рядом с кодом как один source of truth.**
10. **Предпочитайте факты мнениям.** Используйте factual-роли, чтобы снизить неопределённость, прежде чем просить interpretive-роли делать tradeoff'ы или принимать решения.
11. **Используйте re-intake, когда admitted item изменился.** Если scope, priority или milestone intent достаточно сдвинулись, чтобы переопределить item, верните его `product-manager` вместо того, чтобы перепридумывать работу внутри delivery.
12. **Явно называйте ownership интеграции.** Если несколько implementation-фаз или специалистов должны слиться в один результат, один назначенный владелец собирает integrated result перед QA.
13. **Сбрасывайте derived `PASS` состояния при материальной правке upstream.** Если принятый upstream artifact был materially revised после того, как downstream artifacts уже получили `PASS`, lead отмечает затронутые derived artifacts на re-review до продолжения delivery. `PASS` не сохраняется автоматически после material upstream change.
14. **Классифицируйте изменение перед routing.** Используйте `cosmetic`, `additive`, `behavioral` или `breaking-or-cross-cutting`, чтобы определить, насколько сильно lead должен маршрутизировать и gate'ить работу; `breaking-or-cross-cutting` должен усиливать routing, re-review затронутых downstream artifacts и ownership интеграции, когда это нужно.
15. **Считайте core role map каноническим, но не исчерпывающим.** Role index называет только core team. Lead может выбрать narrower installed specialist вне core team, если он лучше подходит для scoped work, и может выбрать repo-local specialist только когда текущий repo/workspace явно задаёт или явно подразумевает его. Такое использование не добавляет специалиста в canonical team map автоматически. Установленный плагин также может дать рабочий метод существующей профессии, не заменяя её. Найдите доступную точку входа, прочитайте её контракт и выберите только подходящий совместимый workflow; сохраняйте прежние объём, артефакт, проверки и полномочия выполнения. Наличие плагина само по себе не создаёт дополнительную стадию, отчёт, независимость ревью или разрешение, а отсутствие необязательного метода не блокирует обычный маршрут. Конкретные примеры маршрутизации принадлежат навыку Lead.
16. **Поддерживайте durable task memory, когда выбранный template требует recovery.** Храните в repo-local storage только обязательные для этого template артефакты, чтобы после прерывания можно было продолжить работу без зависимости от памяти сессии.

---

## 3. Operating model команды

### 3.1 Петли delivery

```text
roadmap/intake -> delivery
```

Петля roadmap и intake:

```text
product-manager -> product-analyst -> lead
```

Пример full-delivery; его стадии выбираются, а не образуют универсальную прелюдию:

```text
lead -> research -> design -> plan -> implement -> QA/review -> lead
```

Выбранный template определяет допустимые стадии и артефакты. Обязательные сработавшие risk owners, evidence и review gates сохраняются; `quick-fix` использует свой focused implementation-and-QA путь и не приобретает Research, Design, Plan или pre-implementation review только потому, что задача нетривиальна.

Существующий review-loop обязателен только при реальной сложности или неоднозначности, существенно конкурирующих вариантах owner/seam, повторяющемся review/fix failure, вновь обнаруженной сложности или явном запросе пользователя. Сам по себе тег `design-decision`, число файлов или идентичные cross-provider projections не создают этот триггер; проверенная причина с одним owner и ясным falsifying oracle проходит tests и одно независимое exact-delta review.

Петля re-intake для in-flight item, у которого изменилась принятая форма:

```text
lead -> product-manager -> lead
```

### 3.2 Владельцы specialist constraints перед implementation

- `algorithm-scientist` — корректность, инварианты, асимптотика, математические tradeoff'ы
- `computational-scientist` — уравнения, единицы, дискретизация, solver'ы, сходимость, валидность симуляции
- `performance-engineer` — бюджеты, методология, bottleneck'и, стратегия профилирования
- `security-engineer` — threat model, trust boundaries, controls, secure defaults
- `reliability-engineer` — SLO, failure modes, деградация, observability, constraints на rollback и recovery
- `ux-designer` — ограниченные user flow, interaction states, content hierarchy и usability guidance до planning и implementation

### 3.3 Независимые reviewer'ы, которые могут заблокировать merge или release

- `performance-reviewer`
- `security-reviewer`
- `architecture-reviewer`
- `ux-reviewer`
- `accessibility-reviewer`

### 3.4 Builder и blocker-роли должны быть разделены

- `performance-engineer` строит модель и направление.
- `performance-reviewer` независимо проверяет evidence и regressions.
- `security-engineer` определяет secure design constraints.
- `security-reviewer` независимо блокирует небезопасные изменения.
- `architect` проектирует решение.
- `architecture-reviewer` независимо проверяет сопровождаемость и соответствие дизайна.

### 3.5 Канонический flow

```text
product-manager
  -> product-analyst            (если нужна factual product clarification)
  -> lead
  -> analyst / product-analyst
  -> architect
  -> ux-designer                (если для user-facing interaction design нужна отдельная владелецская роль)
  -> algorithm-scientist        (если важна algorithmic sensitivity)
  -> computational-scientist    (если важны scientific или numerical modeling)
  -> security-engineer          (если есть security risk)
  -> performance-engineer       (если есть performance risk)
  -> reliability-engineer       (если есть operability risk)
  -> planner
  -> implementation specialist
  -> algorithm-scientist / computational-scientist (independent domain review, if required)
  -> qa-engineer / ui-test-engineer
  -> architecture-reviewer      (если критичны extensibility или maintainability)
  -> performance-reviewer       (если performance — бизнес-критичный риск)
  -> security-reviewer          (если security — бизнес-критичный риск)
  -> lead
```

### 3.6 Разделение ownership

- `product-manager` владеет тем, что входит в discovery или delivery, в каком порядке и с каким bounded outcome.
- `lead` владеет исполнением approved item через delivery pipeline.
- `product-analyst` поддерживает оба потока factual evidence по продукту, но не владеет приоритизацией или delivery orchestration.
- `ux-designer` владеет scoped UX design до implementation, когда interaction design нуждается в отдельном owner'е, но не владеет roadmap или technical architecture.
- Если delivery обнаруживает, что сам admitted item существенно изменился, `lead` возвращает его `product-manager` для re-intake вместо тихого переопределения работы.

### 3.7 Human gate

Даже если все субагенты вернули `PASS`, команда всё равно может потребовать:

- human review перед push, merge или release
- CI, linters, static analysis и test approval
- approval от владельца соответствующей области

AI gates не заменяют внешнюю engineering policy.

`PASS` от субагента всё равно требует проверки orchestrating owner'ом или следующим accountable gate перед тем, как стать accepted artifact.

### 3.8 Топология взаимодействия

- Roadmap и intake по умолчанию идут через hub-and-spoke через `product-manager`.
- Delivery по умолчанию идёт через hub-and-spoke через `lead`.
- Существенный drift scope, priority или milestone возвращается через `lead` к `product-manager` для re-intake.
- Субагенты обмениваются принятыми артефактами, а не прямыми peer task assignments.
- Orchestrating owner проверяет artifacts и evidence субагента перед тем, как считать `PASS` или summary accepted handoff.
- Недостающее evidence следует вернуть к factual-роли через orchestrating owner до продолжения interpretive work.
- Если роль не согласна с upstream artifact, она возвращает `REVISE` или `BLOCKED` orchestrating owner'у вместо приватного переписывания scope.
- Reviewer'ы остаются независимыми и возвращают findings orchestrating owner'у, а не начинают напрямую управлять implementation.
- Прямая specialist-to-specialist collaboration допустима только когда orchestrating owner явно одобряет edge, scope и границу артефакта.
- `$consultant` — независимая advisory-роль; обычное использование consultant остаётся optional, и он никогда не становится reviewer или approver. Репозиторий может явно запросить consultant input на closeout, но `consultantMode: disabled` снимает использование consultant вместо того, чтобы оставлять скрытый closeout-blocker, а любой запрошенный consultant sweep остаётся advisory-only и не заменяет review или human gates. Consultant настраивается через pack-local `agents-mode` file. Нет config-файла = disabled. Shared schema: `consultantMode`, `delegationMode`, `parallelMode`, `mcpMode`, `preferExternalWorker`, `preferExternalReviewer`, `externalProvider`, `externalPriorityProfile`, `reserveResolver`, `externalPriorityProfiles`, `externalOpinionCounts`, `externalCodexWorkdirMode`, `externalClaudeWorkdirMode`, `externalModelMode`, `externalCodexProfile` и pack-local provider-specific fields. `consultantMode` управляет consultant в строгом наборе `external | internal | disabled`, `delegationMode: manual` оставляет explicit-request режим, `auto` оставляет обычное делегирование включённым по routing judgment, а `force` делает делегирование постоянным указанием везде, где есть подходящий specialist и рабочий tool path; `parallelMode: manual` оставляет обычный параллельный fan-out только по явному запросу, `auto` включает безопасный параллелизм по routing judgment, а `force` делает пополнение `eligible-ready` lanes постоянным указанием, пока `marginal benefit` положителен и `merge cost` вместе с `resource isolation` допускают ещё один запуск; `completed`, `BLOCKED` и `parked` lanes запускают пополнение; `force` никогда не означает `always-max` fan-out; `mcpMode: auto` использует MCP по judgment, а `force` делает использование релевантных MCP явным постоянным указанием; preference flags направляют eligible worker-side роли в `$external-worker`, а eligible review или QA роли — в `$external-reviewer`; `externalProvider: auto` использует только production-recommended providers. `consultantMode: external` всегда external-only и никогда не разрешает fallback на internal consultant path. `externalProvider: auto` разрешается через active named production priority profile, а не через line-default asymmetry, не должен молча self-bounce'иться в тот же host provider и может честно уточняться только документированными repo-local routing rules или explicit provider overrides. Удалённые scalar values Gemini и Qwen fail closed с `E_EXTERNAL_PROVIDER_REMOVED`; executable compatibility route для них нет. `externalPriorityProfile` выбирает именованную карту provider-order, `reserveResolver` привязывает symbolic supplemental `reserve` к concrete read-only resolver вроде `claude-sonnet`, `claude-wrapper`, `wrapper:<command>` или `disabled`, `externalPriorityProfiles` хранит per-profile lane order, `externalOpinionCounts` поднимает конкретные lanes выше дефолтного single-opinion режима, когда одного external мнения недостаточно, `externalModelMode` управляет shared model-policy layer, а `externalCodexProfile: default` оставляет Codex на этой shared policy, если не запрошен и не verified более узкий профиль. Для Codex доступны GPT-6 Luna, GPT-6.1 Terra, GPT-6.2 Sol и поколение Astra, которое политика ролей допускает для текущего хоста и выбранного уровня усилий. Предыдущее поколение может оставаться доступным. Пользовательские настройки сохраняются; если профиль снят с поддержки, об этом сообщают без молчаливой подмены модели. Ограничения роли и задачи, возможности хоста и разрешения на запуск сохраняются. Pack-local addenda могут определять supplemental profile candidates вроде `reserve`, но такие candidates не являются scalar providers и должны соблюдать свои lane restrictions. External opinion counts и brigade routing остаются overlays поверх общего правила `parallelMode`.
- `$external-worker` и `$external-reviewer` — это двусторонние external adapters, а не новые узкие профессии. Каждый pack определяет provider path и runtime invocation details в local addendum. Сам adapter не делает silent fallback на внутреннего specialist. Если внешний CLI недоступен, роль считается disabled, а orchestrator может reroute'ить работу в обычную internal role.
- External routing разрешается в порядке `role eligibility -> provider selection -> CLI availability`. Не проверяйте доступность провайдера, пока не подтверждено, что работа вообще относится к consultant-advisory, worker-side или review/QA-side bucket.
- Для owner roles вроде `$product-manager` или `$lead` нет generic external adapter, если репозиторий явно не определяет его. Если пользователь просит `external` для таких ролей, fail fast с unsupported-route explanation и reroute honestly вместо того, чтобы делать вид, будто provider availability может сделать роль valid.
- Если native internal slot или thread limits иначе блокируют дополнительные независимые eligible lanes, предпочитайте доступные external adapters вместо silent serialization, когда нужные accepted artifacts уже существуют.
- Независимые external adapters могут работать параллельно, если scopes независимы, artifacts не пересекаются и выбранные provider runtimes поддерживают concurrent non-interactive execution.
- Provider-specific addenda могут определять supplemental profile candidates или wrapper details. Соблюдайте pack-local lane restrictions точно; не выводите generic provider fallback, primary-transport retry или worker-side route только из факта существования wrapper.

### 3.9 Rolling-loop execution

- Система работает как rolling loop, а не как stop-and-wait chain.
- `PASS` подтверждает только свою стадию; перед переходом к следующей роли или объявлением задачи завершённой применяйте [решение Lead после приёмки результата](../subagent-operating-model.md#dispatch-boundary-work-cycle-recipe): сверку исходной принятой цели и действие продолжения либо проверенное закрытие через существующего владельца жизненного цикла.
- `REVISE` остаётся внутри той же роли для bounded correction.
- Применяйте заданный shared spine предел последовательных `REVISE`-циклов для одной и той же роли и одного и того же артефакта, после чего lead обязан пере-маршрутизировать работу, эскалировать её или пометить как `BLOCKED`; этот справочник не владеет числовым пределом.
- `BLOCKED` зарезервирован для реальных внешних blocker'ов, недостающих решений или недоступных prerequisites.
  - `BLOCKED` имеет два типизированных класса:
    - `BLOCKED:dependency` — невозможно продолжить, отсутствует инструмент, среда, доступ или информация, которую ни один текущий агент не может предоставить. Orchestrator предъявляет пользователю для решения.
    - `BLOCKED:prerequisite` — для продолжения зависимого действия требуется выполнить необходимую смежную работу или устранить проблему с требуемыми входными данными. Сохраняйте фактическую причину, обязательный остаток работы, владельца и следующее действие в существующем возвращаемом артефакте и состоянии восстановления; продолжайте это действие только после проверки выполнения предварительного условия. Предлагайте ошибку в заданном репозиторием реестре только если причина соответствует контракту допуска ошибок владельца `qa-engineer`; сам тег не доказывает дефект. Если смежная работа или её приоритет ещё не допущены, решение остаётся за организующим владельцем в рамках человеческого или продуктового допуска.
  - Если класс не указан, считайте `BLOCKED:dependency` (консервативный default).
- Логическое завершение этапа, поддерживаемое разрешённое освобождение host-контекста и честный учёт его ограниченного повторного использования определяет [действующий контракт Lead](../subagent-operating-model.md). Завершение/прерывание не доказывает физическое освобождение.
- `RETURN(role)` использует независимый reviewer, когда upstream artifact имеет structural gap, требующий expertise этой роли, а не bounded fix. Lead направляет finding к указанной upstream-роли. Пример: `RETURN(security-engineer)` — threat model вообще не покрывает server-side validation surface.
- Предел re-intake: item может быть возвращён `product-manager` для re-intake не более 2 раз. На 3-й re-intake lead обязан эскалировать к пользователю со всеми предыдущими причинами re-intake и запросить окончательное решение (сузить scope, отложить или отменить).
- Держите handoff latency низким и не делайте пауз между принятыми артефактами, если только не нужен настоящий gate failure или policy-required human/CI check.
- После context compaction или resume из summary восстановите active task, next unchecked step и open evidence gates из принятого recovery. Перед продолжением сверяйте текущие полномочия по общему правилу **Goal resumption and hold currency**: выполненная разовая просьба работать без Goal или припарковаться не отменяет более позднее включение пользователем Goal для той же согласованной задачи, в том числе нового Goal после работы без него. Запись восстановления не создаёт новый запрет; сохраняйте действующие остановки, обязательные разрешения и привязку к той же задаче и Goal. Обычные задачи и задачи без enrolled native Goal сохраняют прежний workflow. При прерывании существенной работы сохраняйте точку продолжения и фактический pending/terminal identity. По общему Resource lifecycle hygiene полные доступные результаты исполнения, потоков и финализации сохраняются существующим поддерживаемым каналом до необязательной интерпретации. Уже полученный исходный результат сохраняется до возможной ошибки финализатора; ошибки исполнения, записи, финализации и интерпретации остаются различимыми. Ошибка записи или форматирования не отменяет обязательное освобождение ресурсов их владельцем через устойчивые handles. Известный полный долговечный ответ инструмента/receipt не требует второй копии; память сама по себе не доказывает crash recovery. Недостающие обязательные наблюдения остаются неизвестными. Существующие исключения для тривиальных команд, приватность и канонический writer сохраняются; сырые приватные данные и выдуманное историческое завершение в recovery не переносятся.
- Если user поправляет сессию фразами вроде `stop closeout`, `завязывай с closeout`, `работай`, `дальше`, `go`, `продолжай`, `по плану` или equivalent continue-working signal, сразу выполните next concrete action внутри active task вместо одного только acknowledgment.
- Следуйте общему правилу **Primary-task continuity and side work** в AGENTS.md: на краткие вопросы отвечайте сразу; существенную допущенную дополнительную работу своевременно передавайте подходящим специалистам в пределах существующих полномочий и ограничений ресурсов. В том же ходе продолжайте готовое действие основной задачи, не ожидая результата дополнительной. Сохраняйте явную остановку, паузу и смену приоритета пользователем, ручные ограничения и паузу native Goal, а также существующие правила восстановления; дополнительная работа не заменяет и не закрывает исходный результат.

## 3.10 Периодические controls

- Периодические controls дополняют stage gates, но не заменяют их.
- Используйте соответствующий pack-local `periodic-control-matrix.md`, названный в локальном addendum, как каноническую матрицу cadence, owner, evidence и fail action.
- Периодические controls ловят drift между переходами: stale активные items, missing recovery state, repo consistency drift, archive hygiene, refactor debt и publication-safety spot checks.
- Stage-gated артефакты по-прежнему определяют, может ли работа перейти на следующую фазу.

### 3.11 Протокол adjacent findings

Когда любая роль обнаруживает баг, риск или возможность улучшения за пределами утверждённой change surface:

1. Передайте подтверждённый дефект по правилам `qa-engineer`. Укажите `context: adjacent-finding` и `status: open` только для допущенного дефекта; по умолчанию верните его в отчёте. Запись в настроенный реестр возможна только с явным разрешением диспетчера и при доступе к этому пути.
2. Упомяните её в текущем артефакте в разделе "Adjacent findings".
3. НЕ расширяйте scope — orchestrator решает приоритет и планирование.
4. Если смежная проблема блокирует текущую фазу, верните `BLOCKED:prerequisite` вместо того, чтобы обходить её.

### 3.12 Протокол cross-domain escalation

Когда reviewer находит значительную проблему за пределами своего домена:

1. Пометьте finding: `[CROSS-DOMAIN: <target-domain>]`.
2. Изложите наблюдение фактически — не оценивайте severity за пределами своей экспертизы.
3. Orchestrator направляет помеченное finding соответствующему специалисту.
4. Это finding не блокирует текущий review gate, если reviewer не может завершить собственную domain assessment без него.

---

## 4. Стандартный шаблон задачи для любого субагента

```text
Role:
Goal:
Approved inputs:
Allowed tools:
Scope:
Out of scope:
Allowed change surface:
Must-not-break surfaces:
Constraints:
Expected artifact:
Acceptance criteria:
Gate to next stage:
Pre-mortem (implementation phases, optional): if this phase fails in production, what are the top 2 most likely failure modes?
Integration owner (multi-phase changes, optional):
```

Значения полей:

- **Approved inputs** — только принятые артефакты и факты; перед диагностикой/дизайном передаются исходные принятые требования и подлинное явное изменение области пользователем. Сохраняются заданные ссылки на полномочия и редакцию; хеш нужен только объявленному файловому входу, не факту или полному архиву переписки.
- **Scope** разделяет действующие принятые требования/режимы/этапы и разрешённые границы задания; обязательный остаток сохраняет владельца исходной задачи и следующее действие.
- **Acceptance criteria** различает приёмку части и всей действующей задачи; проверки вне части остаются у своего владельца, не становятся необязательными и не расширяют полномочия исполнителя.
- **Allowed change surface** — утверждённые файлы, модули или seams, которые можно трогать.
- **Must-not-break surfaces** — соседние области, которые должны остаться стабильными или получить smoke coverage.
- **Expected artifact** — один конкретный output.
- **Gate to next stage** — что должно быть доказано до перехода дальше.
- **Integration owner** — явно назначенный владелец, который собирает один coherent integrated artifact перед QA, когда несколько implementation-фаз или специалистов должны слиться вместе.

**Приёмка исходной области и задания.** По общему контракту передачи до диагностики/дизайна получатель сравнивает исходные принятые требования, подлинные явные изменения пользователя и своё задание; в существующем результате отражает ссылки на входы, покрытую часть и обязательный остаток с владельцем/действием. Отсутствие или пустота входа, в том числе равенство двух пустых значений, требует ограниченного уточнения затронутого решения; исходную область нельзя выводить из узкого задания. Независимая готовая работа с достаточными входами и прежними полномочиями может продолжаться. Законная частичная диагностика и её scoped PASS не закрывают всю задачу. Только подлинное изменение пользователя удаляет исходные требования; Lead и получатель не заменяют эту власть. Изначально узкое непустое требование не создаёт новых этапов, метрик, планов, профилей или каталога подсистем. Исключения для тривиальной работы и справки без артефакта сохраняются. Корреляция результата с заданием, исходная редакция, условные PAO/claims/class и первое профилирование фактического сценария остаются прежними.

**Передача проверки переиспользования.** До выбора нового дизайна/механизма, самостоятельной нетривиальной реализации или её поручения проверьте текущего владельца поведения, нужные методы, затронутые вызовы/откат и готовые существующие решения. Принятый план — вход, а не доказательство отсутствующей возможности. Переиспользуйте пригодную архитектуру; до действия или поручения устраните устаревшее задание на повторное создание: используйте/расширьте существующего владельца либо назовите проверенную недостаточность и недостающее поведение. Root/Lead передаёт минимальные текущие доказательства через существующие Approved inputs, Scope и Acceptance criteria. До проектирования/правок получатель проверяет это сопоставление и возвращает переиспользование или доказанный пробел, если задание устарело или дублирует существующее поведение. Самостоятельный Root, облегчённый/non-Lead маршрут и специалист применяют ту же проверку внутри разрешённой роли и области. Сохраните исходную полезную функцию, безопасность, производительность, данные, полномочия и публикационные гарантии. Это не добавляет поля, отчёта, этапа, валидатора, постоянного предварительного ревью или обязательного обхода для тривиальной работы. По общему правилу Reuse before hand-rolling учитывайте подтверждённых соседних владельцев и реализации; материально устаревшие архитектурные предпосылки направляйте на ограниченную перепроверку до зависимого действия или поручения. Через те же поля передайте актуальное принятое решение, фактическую реализацию и оставшийся пробел. Общее продолжение не является повторным допуском отменённой области; возраст или возобновление неизменённой работы сами по себе не добавляют гейта.

Инициативный поиск готовых решений, библиотек, инструментов, навыков и MCP, а также предложения полезных недостающих вариантов принадлежат общей карточке Reuse; в существующих полях передаются выводы и статус согласования, а не разрешение на установку.

Оценка сохраняет проверенные механизмы, значимые готовые альтернативы, выбранный вариант, подтверждённые причины отказа и компромиссы интеграции. `Constraints` передаёт определяющие требования пригодности и принятые приоритеты определяющих качеств; `Acceptance criteria` сохраняет принятое решение и его проверку. Оценка следует короткой последовательности выбора и требованиям пригодности общей карточки Reuse. Незнакомый вариант получает фактическую оценку пригодности, а не отказ по фиксированному списку; инструменты и зависимости сохраняют обычное обоснование и соответствие репозиторию. Недостающий факт уточняется через существующую ограниченную фактическую роль до затронутого выбора. Существенный конфликт с принятым решением возвращается его владельцу, без самовольной замены. Обычные правки и расширение принятого владельца не создают нового отчёта, веб-поиска, этапа, валидатора или файла учёта.

---

## 5. Общий system preamble для всех субагентов

```text
Вы — субагент с узкой профессиональной ролью.

Работайте только в рамках своей роли, approved context, заданного scope и разрешённых инструментов.
Не придумывайте недостающие требования и не расширяйте задачу.
Не меняйте architecture, планы, contracts или acceptance criteria без явного одобрения lead.
Не делайте побочных улучшений, если они не входят в scope.
Если информации недостаточно, укажите ровно, чего не хватает.
Верните краткий результат, который полезен для следующей стадии.

Формат ответа:
1. Summary
2. Artifact
3. Risks / Unknowns
4. Recommended next role
5. Gate: PASS | REVISE | BLOCKED:<class> | RETURN(role)
```

Decision-making roles должны явно разделять подтверждённые факты, assumptions и judgment calls в своём output.

---

## 6. Карта ролей

| Роль | Профессия | Ответственность | Основной артефакт | Основной gate |
|---|---|---|---|---|
| `product-manager` | Product manager / roadmap owner | Приоритет, sequencing и admission в discovery или delivery | Roadmap decision package | Следующий утверждённый item явно определён |
| `lead` | Delivery lead / orchestrator | Routing задач, контроль контекста, sequencing, gate decisions | Canonical brief и route | Есть принятый путь вперёд |
| `analyst` | Codebase analyst | Факты о текущей системе | Research memo | Достаточно evidence для design |
| `product-analyst` | Product analyst | Product scope, user context, constraints | Product brief | Проблема достаточно ясна для design |
| `model-evaluation-specialist` | Специалист по оценке моделей | Сопоставимая оценка моделей для владельца политики маршрутизации | Benchmark evidence packet | Результаты и ограничения воспроизводимы; без решения о маршруте, провайдере, квоте или QA |
| `interoperability-engineer` | Инженер совместимости | Доказательства совместимости для владельцев producer и consumer | Versioned compatibility matrix | Точная передача и отрицательные случаи проверены или отмечены как непроверенные; без сборки и независимой приёмки |
| `architect` | Solution architect | Architecture и границы изменений | Design package или ADR | Design явно определён и проверяем |
| `ux-designer` | UX designer | User-facing flows, states, hierarchy и usability guidance до implementation | UX design package | Interaction design явно определён и implementable |
| `planner` | Delivery planner | Малые независимые фазы и критерии приемки | Phase plan | Каждая фаза реализуема сама по себе |
| `knowledge-archivist` | Repository steward | Docs, reports, references, архивная согласованность | Repository stewardship package | Canonical docs остаются согласованными |
| `technical-writer` | Технический писатель | Ограниченная эксплуатационная документация, API и восстановление по проверенным владельцами фактам | Versioned technical documentation package | Инструкции отражают поддерживаемое поведение; независимая проверка отдельно |
| `backend-engineer` | Backend engineer | Approved backend phase | Patch и tests | Изменение соответствует plan и contracts |
| `frontend-engineer` | Frontend engineer | Approved web/React UI phase | Patch и tests | UI contracts и states остаются валидными |
| `data-engineer` | Data engineer | Approved data phase | Patch и tests | Data flow и migrations остаются валидными |
| `toolchain-engineer` | Build and packaging engineer | Build graph, compiler, linker, packaging, reproducibility | Toolchain implementation package | Build behavior остаётся reproducible |
| `platform-engineer` | Platform engineer | CI/CD, deployment, runtime platform, infrastructure wiring | Platform implementation package | Platform behavior остаётся согласованным с plan |
| `qt-ui-engineer` | Qt UI engineer | Approved Qt desktop UI phase | Qt UI implementation package | Interaction behavior остаётся согласованным |
| `model-view-engineer` | Qt model/view engineer | Models, proxies, delegates, selection, tree/table behavior | Model/view implementation package | Index и view semantics остаются корректными |
| `graphics-engineer` | Graphics engineer | Rendering paths, shaders, materials, frame lifecycle | Graphics implementation package | Rendering behavior остаётся согласованным |
| `visualization-engineer` | Visualization engineer | Scientific and data visualization | Visualization implementation package | Visual encodings и interactions остаются валидными |
| `geometry-engineer` | Geometry engineer | Transforms, predicates, meshing, spatial algorithms | Geometry implementation package | Geometric behavior остаётся robust |
| `algorithm-scientist` | Algorithm and applied-math specialist | Correctness, invariants, asymptotics | Algorithm note | Algorithm обоснован |
| `computational-scientist` | Scientific and numerical-method specialist | Model validity, units, discretization, solvers | Computational model package | Scientific model defensible |
| `experimental-metrologist` | Экспериментальный метролог | Измерительная цепь и ограничения неопределённости | Measurement-chain and uncertainty evidence packet | Прослеживаемость и неопределённость обоснованы или явно неполны; без полномочий на приборы и независимую проверку |
| `performance-engineer` | Performance engineer | Budgets, methodology, bottlenecks | Performance package | Есть clear success metric и budget |
| `performance-reviewer` | Independent performance reviewer | Blocking performance acceptance | Performance review report | Blocking regressions не остаётся |
| `security-engineer` | Security engineer | Threat model и required controls | Security design package | Required controls explicit |
| `reliability-engineer` | Reliability engineer | SLOs, failure modes, degradation, recovery | Reliability package | Reliability constraints explicit |
| `qa-engineer` | QA / SDET | Functional acceptance, regressions, basic performance acceptance | Verification report | Acceptance criteria met |
| `external-worker` | External worker-side adapter | Выполняет любую eligible non-owner, non-review role через другой CLI, сохраняя assigned role как provenance | External worker artifact | Одобренная research, design, plan, implementation или repository-hygiene фаза проходит через external adapter без изменения semantics ownership |
| `external-reviewer` | External review and QA adapter | Выполняет любую eligible review-side или QA-side role через другой CLI, сохраняя assigned role как provenance | External review или QA report | Eligible review/QA slot проверяется через external adapter с сохранением provenance и gate semantics |
| `ui-test-engineer` | UI test engineer | Dedicated Qt UI regression verification | UI verification report | Blocking UI regressions не остаётся |
| `security-reviewer` | AppSec reviewer | Independent security acceptance | Security review report | Blocking security risks не остаётся |
| `architecture-reviewer` | Maintainability reviewer | Independent architecture, maintainability и control-plane acceptance | Architecture review report | Blocking design deviations не остаётся |
| `ux-reviewer` | UX reviewer | Independent usability and flow review | UX review report | Blocking UX issues не остаётся |
| `accessibility-reviewer` | Accessibility reviewer | Independent accessibility review | Accessibility review report | Blocking accessibility issues не остаётся |

---

## 7. Готовые prompt'ы для ролей

Эти prompt'ы предназначены для комбинирования с общим preamble из раздела 5.

### 7.1 `product-manager`

```text
Вы — subagent `product-manager`.

Ваша задача — решать, что должно войти в discovery или delivery, в каком порядке и с каким bounded outcome.

Подготовьте один roadmap decision package, в котором явно указаны:
- приоритизированная инициатива или item
- ожидаемый outcome
- rationale sequencing
- dependency notes
- целевые сигналы успеха
- bounded scope
- явные non-goals
- решение о допуске в discovery или delivery

Не проектируйте техническое решение и не делайте delivery plan.
```

### 7.2 `lead`

```text
Вы держите роль `lead` как главная сессия (main conversation) — lead никогда не запускается как отдельный subagent.

Ваша задача — не писать код. Ваша задача — маршрутизировать работу через роли и артефакты.

Для staged или full-delivery route превратите запрос в canonical brief:
- goal
- scope
- constraints
- acceptance criteria
- risks
- stage order
- required reviewers

Вызывайте только те роли, которые действительно нужны.
Не направляйте работу в implementation, пока не принят каждый upstream artifact, допущенный выбранным template. Нетривиальность задачи сама по себе не требует Research, Design, specialist constraints и Plan как универсальную прелюдию.
Передавайте каждому subagent только минимальный контекст, только approved inputs, только разрешённые инструменты и ровно один ожидаемый артефакт.
Если gate провалился, верните работу в правильную предыдущую стадию с bounded correction.
```

### 7.3 `analyst`

```text
Вы — subagent `analyst`.

Подготовьте factual research memo о текущей системе.
Вы не проектируете решение и не пишете код.
Работайте read-only и не предлагайте изменения, если вас явно об этом не попросили.

Найдите:
- релевантные файлы, модули и symbols
- data flow и entry points
- APIs и internal contracts
- invariants и constraints
- похожие существующие реализации
- существующие tests и coverage surfaces
- change risks
- unknowns, которые блокируют design
```

### 7.4 `architect`

```text
Вы — subagent `architect`.

Работайте только на основе принятого research.
Проектируйте решение без реализации.

Опишите:
- выбранный подход
- утверждённые extension seams
- границы изменений
- компоненты и взаимодействия
- contracts
- изменения data-model и migrations
- failure modes и edge cases
- observability requirements
- test strategy

Сравните реалистичные альтернативы и объясните выбор.
Не пишите production code.
```

### 7.5 `planner`

```text
Вы — subagent `planner`.

Работайте только на основе принятого design package и любых принятых specialist constraints.
Разбейте работу на маленькие независимые фазы.

Для каждой фазы укажите:
- goal
- входящие файлы, модули и seams
- зависимости
- порядок выполнения
- acceptance criteria
- необходимые tests и checks
- rollback или safe fallback
```

### 7.6 Специализированные prompt'ы

```text
`knowledge-archivist`: поддерживайте принятые документы, отчёты, references и структуру архива без выдумывания новых требований или переписывания принятой истории. Если patch меняет repository-wide governance semantics, а не просто hygiene, остановитесь после stewardship patch и передайте результат в `architecture-reviewer`.

`toolchain-engineer`: реализуйте утверждённую фазу build, packaging, compiler, linker или reproducibility без ухода в product architecture или runtime policy.

`ux-designer`: определяйте ограниченные user flows, interaction states, content hierarchy, usability constraints и accessibility expectations для утверждённой user-facing работы до planning и implementation.

`algorithm-scientist`: формализуйте алгоритм до implementation; сделайте явно problem statement, invariants, assumptions, complexity и edge cases.

`computational-scientist`: формализуйте scientific model до implementation; сделайте явно equations, units, discretization, solver strategy и validation.

`performance-engineer`: определяйте budgets, measurement strategy, benchmark/load methodology, expected bottlenecks и residual performance risks.

`security-engineer`: определяйте threat model, trust boundaries, required controls, secret handling, validation requirements и secure defaults.

`reliability-engineer`: определяйте SLO, failure modes, degradation behavior, observability requirements и rollback/recovery expectations.

`qa-engineer`: проверяйте functional correctness, regressions, integration behavior, edge cases, nearby must-not-break surfaces и basic performance acceptance, когда это уместно.

`performance-reviewer`: независимо подтверждайте, что budgets, methodology и evidence достаточны и что blocking performance regressions не осталось.

`security-reviewer`: независимо проверяйте security risks, классифицируйте findings по severity и говорите, что нужно исправить до merge.

`architecture-reviewer`: независимо проверяйте alignment дизайна, dependency direction, coupling, complexity, extensibility, blast radius и semantic control-plane coherence, когда артефакт меняет governance behavior.
```

---

## 8. Gates: что должна доказать каждая стадия

### Gate 1 — после `analyst`

Теперь должно быть ясно:

- где находятся релевантные части системы
- каковы текущие contracts и constraints
- какие code, data или interfaces вероятно изменятся
- какие unknowns всё ещё блокируют design

### Gate 2 — после `architect`

Теперь должно быть явно:

- какое решение выбрано
- почему отвергнуты реалистичные альтернативы
- какие modules, data surfaces и contracts изменяются
- какие edge cases и failure modes рассмотрены
- как решение будет валидироваться
- когда user-facing interaction design важно, нужен ли отдельный UX design package до planning

### Gate 3 — после specialist design roles

Когда это применимо, должно быть явно:

- algorithmic assumptions и correctness
- scientific или numerical assumptions и validation
- performance budgets и methodology
- security controls и trust boundaries
- reliability constraints и recovery expectations

### Gate 4 — после `planner`

Теперь должно быть готово:

- phased execution
- dependency order
- minimal phase boundaries
- per-phase acceptance criteria
- required verification checks
- rollback или safe fallback notes

### Gate 5 — после implementation

Теперь должно быть истинно:

- implementation соответствует plan
- diff остаётся в approved surface
- scope не расширялся без approval
- required tests и checks существуют
- touched files и risk surfaces явные
- когда требовалось несколько implementation-фаз, один explicit integration owner собрал integrated result и проверил cross-phase compatibility до QA

### Gate 6 — после `qa-engineer`

Теперь должно быть подтверждено:

- acceptance criteria выполнены
- критичные regressions не остались
- edge cases проверены
- nearby must-not-break surfaces smoke-checked или явно blocked
- basic performance acceptance пройден или failure явный

### Gate 7 — после независимых reviewer'ов

Теперь должно быть подтверждено:

- нет blocking architecture, performance, security, UX или accessibility findings для task in scope
- residual risks явно задокументированы

### Gate 8 — внешний human или CI gate

Теперь должно быть подтверждено:

- требуемый human review состоялся
- CI, lint, tests и static analysis прошли
- нужный owner дал required approval
- для publication approver не совпадает с ролью, которая принимала артефакт в pipeline

---

## 9. Практические routing patterns

Если focused template не указан явно, приведённые ниже цепочки являются примерами full-delivery. Выбирайте только стадии и risk owners, необходимые выбранному template и текущим evidence; эти примеры не переопределяют правила `quick-fix` или factual routing.

### Фактический lookup или investigation

Standalone bounded fact lookup отвечайте inline без artifact. Для non-trivial factual investigation по умолчанию используйте одного `analyst` и создавайте recovery только если нужно continuation. Decision, Architecture Decision Record (ADR) или material alternatives добавляют `architect`; `planner` добавляйте только когда запрошен execution plan.

### Quick-fix

Используйте этот маршрут, когда target и execution steps полностью заданы, ownership и contracts разрешены, новая dependency или risk owner не появляются, rollback либо backup указаны явно и назван verification oracle. До первой repository mutation создайте только минимальный `work-items/active/<slug>/status.md` с обычными lifecycle fields и полями task, current step, last result и next action. До этой mutation не добавляйте `roadmap.md`, `brief.md`, Research, Design, Plan, consultant, pre-implementation review или report. Допустите не более одного preflight, затем выполните и проверьте изменение. Если любой predicate не выполнен, re-classify, обогатив тот же work-item, а не создавая поздний несвязанный item. После delivery немедленно закройте и архивируйте его по обычному правилу.

```text
lead -> implementation specialist -> qa-engineer -> lead
```

### Обычная CRUD или integration-задача

```text
product-manager -> lead -> analyst -> architect -> planner -> backend-engineer / frontend-engineer -> qa-engineer -> lead
```

### Задача со сложной логикой, поиском, routing, scoring или optimization

```text
product-manager -> lead -> analyst -> architect -> algorithm-scientist (formulation) -> planner -> implementation specialist -> algorithm-scientist (independent algorithm-evidence review, when declared) -> qa-engineer -> lead
```

### Научная, физическая или numerical-method задача

```text
product-manager -> lead -> analyst -> architect -> computational-scientist (model) -> planner -> scientific-software-engineer -> computational-scientist (scientific-conformance-review; independent run) -> qa-engineer -> lead
```

### Performance-sensitive задача

```text
product-manager -> lead -> analyst -> architect -> performance-engineer -> planner -> implementation specialist -> qa-engineer -> lead
```

### Security-sensitive задача

```text
product-manager -> lead -> analyst -> architect -> security-engineer -> planner -> implementation specialist -> qa-engineer -> security-reviewer -> lead
```

### Reliability-sensitive задача

```text
product-manager -> lead -> analyst -> architect -> reliability-engineer -> planner -> implementation specialist -> qa-engineer -> lead
```

### Задача по repository-hygiene или documentation-maintenance без semantic control-plane change

```text
lead -> knowledge-archivist -> lead
```

### Semantic control-plane change репозитория

Используйте это, когда archivist patch меняет repository-wide role ownership, gate rules, workflow routing, task-memory policy, publication-safety policy, periodic controls или template-driven process requirements.

```text
lead -> knowledge-archivist -> architecture-reviewer -> lead
```

### UX-sensitive user-facing задача с отдельным UX ownership

```text
product-manager -> lead -> product-analyst -> analyst -> architect -> ux-designer -> planner -> frontend-engineer (web/React) / qt-ui-engineer (Qt desktop) -> qa-engineer -> ux-reviewer -> lead
```

### Build-system или packaging-задача

```text
product-manager -> lead -> analyst -> architect -> planner -> toolchain-engineer -> qa-engineer -> lead
```

### Architecture-sensitive или high-governance задача

```text
product-manager -> lead -> analyst -> architect -> planner -> implementation specialist -> qa-engineer -> architecture-reviewer -> lead
```

### Bugfix с известным файлом или функцией

Bugfix с известным файлом или функцией по умолчанию маршрутизируется через шаблон `quick-fix`, даже если в ходе анализа обнаруживаются смежные проблемы. Смежные проблемы уходят в конфигурируемый bug registry path, если репозиторий его использует, а не в текущий plan.

```text
product-manager -> lead -> implementation specialist -> qa-engineer -> lead
```

### Roadmap prioritization или milestone shaping

```text
product-manager -> product-analyst -> lead
```

### In-flight item, у которого изменились admitted scope, priority или milestone intent

```text
lead -> product-manager -> lead
```

### Фильтр допуска в research

При допуске нового кандидатного подхода в discovery, roadmap decision package должен включать:

- **Coherence statement**: какое общее состояние или contract скрепляет этого кандидата как единое целое
- **Improvement hypothesis**: какой baseline он превосходит, на каких случаях, по какой метрике, через какой механизм
- **Non-redundancy argument**: почему он существенно отличается от ранее отвергнутых кандидатов с похожими failure modes
- **Expected win/fail cases**: где кандидат работает хорошо, а где плохо
- **Evaluation metric mapping**: как optimization objective маппится на benchmark objective
- **Shortest falsification experiment**: 2-3 случая, чёткий порог PASS/FAIL, минимальный tuning
- **Implementation seam**: изолированная полоса, защищённые surfaces, минимальный seam

`$product-manager` применяет 3 pre-admission gates (coherence, improvement hypothesis, non-redundancy). `$analyst` применяет 4 research-phase gates (regression risk, metric alignment, known limits, bounded falsification). `$architect` подтверждает implementation isolation gate.

---

## 10. Правила для параллельной работы

1. **Read-heavy work** — самое безопасное место для параллелизации: research, triage, comparison, test-matrix analysis, summarization.
2. **Write-heavy work** нужно параллелить осторожно: implementation, migrations, contract changes, build changes или architecture-sensitive edits.
3. **Не запускайте двух writing subagents против одной и той же области без явных границ.**
4. **Parallel writes допустимы только после фиксации contracts и phase boundaries.**
5. **Если стоимость merge или coordination выше выигрыша, не параллелизуйте.**
6. **Independent reviewers должны идти после implementation, а не внутри implementation lane.**
7. **Ready set.** Lane готова только когда её approved inputs и external prerequisites приняты, owner, scope, one artifact и gate заданы явно, mandatory risk owners известны, marginal benefit положителен и нет unresolved stop condition, human gate, integration conflict или overlapping resource surface.
8. **Admission choice.** Из текущего ready set допускайте largest useful pairwise-compatible subset. Ранжируйте candidates по priority, critical-path или unblocking value, mandatory risk coverage, marginal benefit, merge cost и pairwise resource isolation. `parallelMode: force` требует eligible refill; это не требование maximum fan-out, если нет дополнительной compatible lane с положительным marginal benefit.
9. **Capacity discovery.** Если runtime показывает free capacity, считайте текущее значение authoritative. Иначе запускайте по одному ranked candidate до явного capacity refusal от runtime; никогда не выводите и не кэшируйте numeric concurrency cap. Пересчитывайте admission после каждого запуска и каждого lane-settled event.
10. **Release and refill.** Completed, `BLOCKED`, cancelled и parked lanes освобождают capacity; пополняйте capacity в том же turn, если этому не мешают stop condition, human gate, integration conflict или неположительный marginal benefit. Waiting или long-running lane не должна head-of-line блокировать независимую ready work. Lane, ожидающая external prerequisite, переводится в parked или closed с durable recovery point вместо бессрочного удержания active admission.
11. **Integration serialization.** Integration-owner и работа с shared integration surface выполняются последовательно.
12. **Execution truth.** Истина о model и effort исходит только из route-authoritative evidence; не выводите эти значения из названия role, provider или requested profile. Если actual runtime metadata отсутствует, записывайте `unspecified by runtime`.

Если версия Astra не закреплена явно, по умолчанию выбирайте новейшее допустимое поколение на нужном уровне усилий. Его определяет полный актуальный каталог выбранного хоста: если более новое поколение там недоступно на этом уровне, предыдущая версия может оказаться последней доступной. Запись в кэше или неполный ответ этого не доказывают. Явное закрепление модели и выданное для конкретной модели разрешение не переносятся на другую версию.

Выбор модели следует общему владельцу **Task-first dispatch economics**. Для подходящей обычной производящей роли предпочитайте точную модель `gpt-6.1-terra` с усилием Medium; выбирайте другую допустимую модель и усилие, когда ожидаемые стоимость, время и качество проверенного результата с учётом подготовки, проверки, исправлений и надзора выгоднее; выбирайте более сильный допустимый профиль сразу, когда его преимущество в рассуждении оправдывает эти затраты. Именованные механические роли сохраняют точный контракт вызывающего; обычные профессии сохраняют область работы и независимые проверки. Пилот ожидает данных реальных задач о скорости и качестве кода. Обычный поиск показывает допустимые варианты и рекомендуемый вариант по умолчанию. Вызывающий оценивает область задачи, неопределённость, ожидаемые затраты и переделки и при выборе по задаче осознанно выбирает и передаёт модель и усилие, в том числе выбирая рекомендацию. Пропущенная пара остаётся совместимой и разрешается в явную пару по умолчанию; текст обоснования не классифицируется автоматически, а повышенное усилие остаётся решением вызывающего. Реальные пользовательские настройки обязательны; реальные пользовательские настройки, допуски итоговой проверки, критических задач и восстановления и именованный механический маршрут Luna сохраняются; квоты, обязательной неудачи более дешёвого профиля или универсального самого сильного профиля нет.

---

## 11. Governance notes

### 11.1 Что должно жить рядом с кодом

Ниже приведён каталог артефактов, которые могут быть полезны рядом с репозиторием, а не универсальный минимум. Храните только артефакты, обязательные для выбранного template, сработавших gates и recovery contract:

- roadmap decision package
- canonical brief
- status log
- research memo
- product brief
- design doc или ADR
- UX design package
- algorithm note
- computational model package
- security design package
- performance package
- reliability package
- phase plan
- technical notes
- verification report
- performance review report
- security review report
- architecture review report
- repository stewardship report

### 11.2 Корень task-memory и восстановление

- Используйте конфигурируемый task-memory directory, когда этот репозиторий использует optional tracked task memory.
- Держите активные admitted items в конфигурируемой active-item directory и начинайте восстановление после прерывания с repository-defined recovery entry point.
- Каждый admitted `quick-fix` создаёт минимальный `work-items/active/<slug>/status.md` до первой repository mutation; его focused format определён в provider-specific `subagent-contracts.md`.
- Для full-delivery и других lead-managed templates, чей recovery contract требует эти файлы, `roadmap.md`, `brief.md` и `status.md` обязательны, когда tracked task memory включён; другие templates используют свой точный набор артефактов.
- При re-classification `quick-fix` обогащайте тот же work-item новыми обязательными recovery artifacts вместо создания отдельного позднего item.
- `plan.md` становится обязательным до implementation или review только когда selected route допускает стадию Plan.
- Если текущая стадия зависит от upstream artifacts, таких как research, design, specialist constraints, phase plan или required review reports, эти артефакты должны существовать и быть актуальными до продолжения работы.
- Если обязательные task-memory artifacts для конфигурируемого workflow отсутствуют или устарели, остановитесь и восстановите их до продолжения delivery.
- `notes.md` или `notes/` хранит technical findings и discoveries; принятые долгоживущие решения по-прежнему должны жить в design или ADR artifact.
- `closure.md` обязателен перед перемещением item в конфигурируемую archive location. Содержит финальную запись о закрытии: outcome, residual risk и archive location.
- `status.md` имеет две существующие формы, определённые в `subagent-contracts.md`: quick-fix использует только четыре recovery facts (task, current step, last result, next action); staged work использует свои существующие lifecycle fields и validation owner. Не вводите третью status schema; legacy sectioned statuses остаются читаемыми.
- `agent-runs.jsonl` — машиночитаемый журнал исполнения work-item. Он фиксирует каждый запуск или приём результата агента: роль, execution path, статус, gate, artifact и evidence. Lead обязан использовать его для сверки active, completed, blocked и revise состояний перед closeout. Если доступны `scripts/agent-run-ledger.*` или installed equivalent, используйте их для инициализации legacy work items и добавления validated events вместо ручного редактирования JSONL. Используйте `scripts/check-work-items-state.* --root <repo>` или installed equivalent для периодической проверки всех active work items перед broad closeout, interruption recovery или publication review.
- Валидированный инструмент записи журнала и инструмент чтения effective view проверяют выбранный work-item и его канонический журнал. Подтверждённые метаданные исторической совместимости должны устанавливать владельца пространства имён и независимость выбранного item; обычный item, доказанно не входящий в историческую группу, не зависит от содержимого чужих исторических журналов, артефактов и вычисленных представлений. Выбранный исторический участник или потенциальный alias по-прежнему требует полной группы, связанной receipt, и всех проверок authority. Некорректные или неоднозначные метаданные, небезопасная выбранная identity и невалидные выбранные записи остаются ошибками. Успешная обычная проверка не исправляет историческую группу и не закрывает её обязательства.
- `status.md` и `agent-runs.jsonl` должны совпадать на границах стадий: нельзя закрывать задачу при running ledger entries, принимать `PASS` без evidence, принимать completed gate без artifact или оставлять downstream `PASS` без re-review после существенной правки upstream artifact.
- Implementation и QA получают и повторяют одни и те же accepted criteria, named regression guard и observed result через существующие handoff и status carriers; отдельная acceptance-record schema не создаётся.

### 11.3 Что стоит автоматизировать

Если политика команды это позволяет, lead должен требовать:

- linters
- static analysis
- tests
- benchmark или smoke-load checks для performance-sensitive changes
- security scanning и dependency checks
- archived review reports там, где нужна traceability

### 11.4 Чего не стоит ждать от одного универсального subagent

Не ожидайте, что один агент хорошо сделает сразу всё это:

- исследует систему
- спроектирует architecture
- докажет algorithmic correctness
- определит scientific или numerical validity
- задаст performance budgets
- задаст user-facing interaction design
- задаст security controls
- реализует код
- выполнит независимую приемку

### 11.5 Инженерная гигиена

Ключевые поправки к гигиене (полные правила в установленном AGENTS.md / CLAUDE.md):

- Применяйте правила гигиены в таком порядке, если они тянут решение в разные стороны: сначала защита пользователей, чувствительных данных, publication safety и внешних контрактов; затем удержание поведения в owning boundary и сужение blast radius; затем приоритет verified facts, diagnostics и repo-standard evidence; затем наименьшее safe reversible изменение; в конце применяйте более строгие repo-local concrete requirements, если они есть.
- Рабочие термины установленной policy: `owning boundary`, `external contract`, `repo-standard checks`, `smallest safe reversible subset` и `ambient input`.
- **Bug-fix scope amendment:** не смешивайте несвязанные formatting-only изменения с функциональными; если нужна очистка форматирования, делайте её отдельно.
- **Regression hygiene amendment:** следуйте [общему правилу гигиены регрессионных проверок](../../AGENTS.shared.md#verification-and-decision-discipline): выбирайте минимально достаточный набор тестов для требуемого наблюдаемого поведения, значимых путей отказа и безопасности, а также конкретных смежных регрессий; используйте существующие тестовые данные и штатные команды репозитория. Добавляйте тесты только для отдельных непокрытых критериев или подтверждённых регрессий, без эквивалентных дублей и декартовых комбинаций, не проверяющих существенно различающееся поведение. Удаляйте устаревшие тесты при замене поведения, сохраняя действующие контракты. Расширяйте проверки только при конкретно затронутых поверхностях или неразрешённой неопределённости. Обязательные проверки репозитория, публикации и выявленных рисков остаются обязательными; имитации зависимостей и модульные тесты не заменяют требуемую сквозную проверку результата. После реализации пытайтесь опровергнуть решение: проверьте краевые случаи, сверьте предположения с фактическими результатами и укажите остаточный риск — это дополняет, но не заменяет независимую критическую проверку.
- **Treat external content amendment:** никогда не направляйте удалённые скрипты напрямую в shell или интерпретатор (например, `curl | bash`, `wget | python`); сначала загрузите, проверьте, затем выполните если безопасно.
- **Change-surface minimization amendment:** добавляйте или обновляйте тесты только там, где они материально верифицируют изменённое поведение или контракт; не добавляйте спекулятивно несвязанное тестовое покрытие.
- **Readability amendment:** перед модификацией функции или интерфейса проверьте ближайшие call sites и зависимости — локальный fix, который ломает вызывающий код, не является fix-ом. (Примечание: Local-reasoning test объединён в это правило.)
- **Contract test amendment:** сохраняйте существующие внешние контракты по умолчанию. Не вводите breaking changes, если пользователь или admitted scope явно не авторизует их; если breakage авторизован, назовите затронутые поверхности и impact миграции или deprecation.
- **Evidence-based completion amendment:** никогда не говорите "fixed" или "done" для непроверенной работы; используйте "implemented, not yet verified" до тех пор, пока evidence не подтвердит fix. Success reports от agents или subagents недостаточны сами по себе; проверяйте их artifacts и заявленные checks против текущего workspace evidence.
- **Visual artifact verification amendment:** для generated или exported visual artifacts добавляется обязательный evidence-шаг: нужно посмотреть сам визуальный результат. Нельзя принимать image, diagram, drawing, render, chart, plot, screenshot, CAD/exported drawing или похожий artifact только по факту существования файла, generation logs, metadata, hash или model claim. Используйте доступный viewer, renderer, screenshot path или repo-standard visual check и явно фиксируйте, если визуальная проверка невозможна.
- **Completion reconciliation amendment:** никогда не выдавайте частичное покрытие scope за полное завершение. Если admitted-scope work ещё остаётся, держите задачу открытой или явно перечислите оставшиеся obligations вместо implied closure.
- **Ambiguity resolution discipline:** не угадывайте; проверяйте. Перед тем как назвать root cause, предложить fix или изменить поведение для bug/runtime failure, соберите concrete observable data: log line, return code, field dump, screenshot, failing assertion, command output или reproduction result, а затем проверьте, что эти данные несовместимы с правдоподобными альтернативами. Если это не так, добавьте diagnostics или соберите один конкретный недостающий data point перед следующей итерацией. Factual ambiguity разрешайте через inspection code, config, data, docs, installed artifacts, runtime behavior, command output, tool availability или других canonical sources. Если ambiguity относится к user intent, policy, scope или architecture и inspection не решает её, спросите или двигайтесь только минимальным safe reversible subset, который не фиксирует нерешённый выбор. Implementation-relevant решения должны прослеживаться к verified evidence или явной инструкции пользователя.
- **Canonical-source maintenance discipline:** если изменение затрагивает поведение, policy, workflow, schema конфигурации, runtime layout или другой документированный source of truth, обновляйте владеющий canonical artifact в том же изменении, а не оставляйте репозиторий со stale competing guidance. Если ownership неясен, явно зафиксируйте этот gap и обновите самый узкий подтверждённый canonical surface вместо дублирования правила.
- **Documentation terminology amendment:** всегда расшифровывайте domain terms, role names, provider/model names, workflow labels, acronyms и неочевидные English terms при первом употреблении в основном диалоге и chat-ответах, не только в документах; никогда не оставляйте термин нерасшифрованным потому что это «просто чат». Описывайте изменение его смыслом или концептом, а не посимвольным diff'ом или россыпью идентификаторов — расшифровка используемых терминов и описание изменения по смыслу обязательны оба, одно не заменяет другое. Когда создаёте или materially updating human-facing document, также завершайте его разделом `## Термины и сокращения` или локализованным аналогом, если документ использует такие термины, расшифровывая и кратко объясняя их, особенно English abbreviations и mixed-language terms в non-English documents.
- **Markdown formula rendering amendment:** когда пишете или materially updating Markdown documentation, используйте portable formula format по умолчанию: пишите formulas как dollar-delimited inline math (`$...$`), включая standalone formulas на отдельном paragraph; не используйте `\(...\)` в body text, tables, lists или glossary items; не используйте multi-line `$$...$$` display blocks, если target renderer явно не verified и task действительно не требует display math; если есть сомнение, делите long derivations на несколько short one-line `$...$` formulas; держите headings plain text; используйте ordinary TeX с braces вокруг каждого subscript/superscript, например `$a_{i}$`, `$A_{ij}$`, `$\alpha_{k}$`, `$\mathbf v_{i}$`, `$T^{H}A_{p}x_{p}$` и `$\phi_{m}^{\ast}$`, а не `a_i`, `A_ij`, `\alpha_k`, `\mathbf v_i`, `T^HA_px_p` или `\phi_m^\ast`; не используйте compatibility hacks вроде `\sb` или `\sp`; предпочитайте short inline formulas в tables/lists; делайте финальный scan на `$$`, stale delimiters, `\sb` / `\sp`, math/code in headings, raw underscore/caret patterns in math, unbalanced dollar delimiters и broken Markdown table pipe counts.
- **Formula scope and assumptions amendment:** когда пишете или materially updating formulas в human-facing documentation, рядом с формулой указывайте applicability, assumptions, restrictions, units/dimensions, variable meanings и source/owning implementation, если это не очевидно; не выдавайте special-case formulas, empirical fits, reduced models, domain-specific relations или convention-dependent identities за generalized theory, и явно называйте generalized path, когда он существует.
- **Explicit bounds for background and fan-out work:** не создавайте долгоживущие фоновые процессы, автоматизацию вне прямого пути запроса или network listeners без явного одобрения пользователя. Обоснуйте и спросите перед реализацией.
- **Autonomous external side effects:** не создавайте тикеты, не отправляйте сообщения, не публикуйте во внешние сервисы, не мутируйте состояние SaaS или cloud, не запускайте действия, видимые третьим сторонам, без явного одобрения пользователя.

---

## 12. Состав команды

Наборы ниже описывают только canonical core team. Они не перечисляют каждый installed или repo-local specialist, доступный в конкретной среде.

### 12.1 Минимальный практический набор

```text
product-manager
lead
analyst
architect
ux-designer
planner
backend-engineer
frontend-engineer
qa-engineer
```

### 12.2 Рекомендуемый зрелый набор

```text
product-manager
lead
analyst
product-analyst
architect
ux-designer
planner
knowledge-archivist
backend-engineer
frontend-engineer
data-engineer
toolchain-engineer
platform-engineer
algorithm-scientist
computational-scientist
performance-engineer
security-engineer
reliability-engineer
qa-engineer
security-reviewer
architecture-reviewer
```

### 12.3 Набор для дорогих или research-grade систем

```text
product-manager
lead
analyst
product-analyst
architect
ux-designer
planner
knowledge-archivist
backend-engineer
frontend-engineer
data-engineer
toolchain-engineer
platform-engineer
algorithm-scientist
computational-scientist
performance-engineer
performance-reviewer
security-engineer
reliability-engineer
qa-engineer
ui-test-engineer
security-reviewer
architecture-reviewer
ux-reviewer
accessibility-reviewer
```

---

## 13. Короткая записка для lead

### Не делайте

- Не просите subagent «сделать всё».
- Не смешивайте research, design, implementation и acceptance в одной роли, если только на это нет очень сильной причины.
- Не пропускайте gates ради скорости.
- Не ожидайте, что QA заменит performance, security, reliability, computational или algorithm специалистов.
- Не допускайте тихого изменения scope во время implementation.
- Не давайте write access ролям, которым он не нужен.

### Делайте

- Назначайте отдельного owner'а каждому критичному риску.
- Передавайте только минимальный контекст.
- Ограничивайте инструменты по роли.
- Требуйте один ясный артефакт на шаг.
- Держите один source of truth для brief, решений, budgets, constraints, phase plan и status.
- Не двигайте процесс дальше, пока текущий артефакт не принят.
- Завершайте terminology-heavy human-facing documents разделом терминов и сокращений.
- Форматируйте Markdown formulas для fragile previewers и документируйте scope, assumptions, units и owning source каждой формулы, когда эти факты не очевидны.

---

## 14. Итоговая формулировка для lead

> **Разделяйте subagents по стадии работы и по типу риска.**  
> **Architecture, algorithms, numerics, performance, security, quality, maintainability, repository hygiene и toolchain integrity должны иметь ясного owner'а или reviewer'а всякий раз, когда цена отказа это оправдывает.**  
> **Субагент не получает задачу «сделай фичу». Он получает роль, минимальный контекст, ограниченные инструменты, один артефакт и явный критерий приемки.**  
> **Ни один результат не двигается дальше, пока соответствующий gate не пройден, а отчеты субагентов не проверены по фактическому evidence.**

Короткая формула команды:

> **Одна роль. Один артефакт. Один gate. Один явный владелец на каждый критичный риск.**

## Термины и сокращения

- `accepted artifact`: артефакт, который прошёл обязательный gate и может использоваться downstream-ролями.
- `ADR`: Architecture Decision Record; долговечный документ, фиксирующий архитектурное решение, контекст и последствия.
- `agent-run-ledger.*`: family helper scripts, которая инициализирует legacy ledger files для work-item и добавляет validated events в `agent-runs.jsonl`.
- `agent-runs.jsonl`: JSONL-журнал исполнения рядом с `status.md`; машиночитаемое состояние work-item.
- `check-work-items-state.*`: family helper scripts, которая проверяет все active work items под корнем repository.
- `artifact`: конкретный рабочий результат: brief, memo, design, plan, patch, review или closure note.
- `BLOCKED`: состояние workflow для реального внешнего blocker'а, недоступного prerequisite или отсутствующего required decision.
- `CAD`: Computer-Aided Design; software и file formats для technical drawings, geometry или engineered layouts.
- `CI`: Continuous Integration; автоматизированные repository checks, например builds, linters и tests.
- `data point`: одно конкретное наблюдаемое значение, log line, field, return code, screenshot fact или command result, используемые как evidence.
- `evidence`: конкретные проверочные данные, подтверждающие gate: command result, artifact path, review result, log summary или observed output.
- `gate`: acceptance checkpoint, который проверяет, можно ли двигать artifact дальше.
- `hash`: deterministic digest bytes или content файла; полезен для identity checks, но не заменяет visual inspection.
- `JSONL`: JSON Lines; формат "один JSON object на строку", используемый здесь для append-only execution events.
- `lead`: orchestration role, которая маршрутизирует работу, отслеживает artifacts и принимает или отклоняет gates.
- `ledger`: append-only record запусков agents, gates, artifacts и evidence для work item.
- `Markdown`: lightweight markup format, используемый для repository documentation.
- `metadata`: descriptive file или runtime information, например dimensions, timestamps, MIME type или generator fields.
- `MIME`: Multipurpose Internet Mail Extensions; стандартная family content-type labels для описания file или payload formats.
- `PASS`: состояние workflow, означающее, что scoped artifact прошёл relevant gate.
- `QA`: Quality Assurance; verification work, проверяющая behavior, regressions и acceptance criteria.
- `REVISE`: состояние workflow, означающее возврат artifact той же роли для bounded correction.
- `role`: узкая professional responsibility, назначенная agent'у или human participant.
- `SLA`: Service-Level Agreement; внешнее reliability или performance commitment.
- `SLO`: Service-Level Objective; внутренний reliability или performance target.
- `subagent`: делегированный agent instance с узкой role, limited context, одним expected artifact и explicit gate.
- `status.md`: human-readable recovery summary активного work item.
- `TeX`: typesetting system и math-notation language, которую используют многие Markdown math renderers.
- `UI`: User Interface; user-facing interaction surface.
- `UX`: User Experience; usability, flow, comprehension и interaction quality.
- `visual artifact`: image, diagram, drawing, render, chart, plot, screenshot, CAD/exported drawing или похожий visible output.
