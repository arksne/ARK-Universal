# PROJECT_MEMORY.md — ARK Universal: план и состояние

Обновлено: 2026-12-04. Рабочий уровень зрелости: **0.1.0-alpha**. Публикация: **ЗАПРЕЩЕНА до явной команды владельца**.
Корень: текущий репозиторий ARK-Universal-3.0 (имя папки историческое). Перед любой работой читать AGENTS.md и этот файл, проверять фактическое состояние Git. Память проекта не равна глобальной памяти ChatGPT.

## Цель и принципы
Единый воспроизводимый агентный фреймворк: MCP + скиллы + вычислительное ядро + адаптеры приложений + независимая проверка. Доказать улучшение результатов на реальных задачах, а не количеством инструкций. Поддержка Windows в первую очередь; русский и английский; минимальный безопасный профиль установки. Модель ИИ остаётся внешней. Не обещать универсальную автономность, AAA-качество или гарантированную точность без экспериментов.

## Проверенная базовая точка (перед текущими изменениями)
- Локальная ветка main, коммит d9b177f (d9b177f54639d4d86d4969ad3640bd9765838831); был синхронизирован с origin/main. Публичный репозиторий arksne/ARK-Universal, исторический prerelease v3.0.0-rc.1. Не менять удалённую историю. Перед следующим этапом проверять локальный Git заново.
- Сборка: 149 runtime-файлов, 110 скиллов, 37 маршрутов Blender workers, 156 базовых инструментов MCP / 160 с опциональным мостом. Регистрация не означает работоспособность каждой операции.
- Ранее 357/357 локальных регрессионных выполнений по семи историческим наборам, включая 8 негативных регрессий; часть использовала частные локальные fixtures и optional dependencies. Это не 357 уникальных тестов. CLI FABRIK и MCP job/confirmation/skill index smoke прошли.
- Два CI запуска опубликованного коммита завершились success; охват — portable smoke, не весь production. npm audit ранее 0 известных уязвимостей на момент проверки; не аудит собственного кода.
- Облачный приватный плагин ранее оставался на 1.0.0-preview.1. Его обновление и переключение старого живого MCP не разрешены сейчас.
- Оригинальные сцены и прежние установки не трогать; отдельный локальный репозиторий — рабочая зона.

## Подтверждённые дефекты повторного аудита
| ID | Приоритет | Модуль / проблема | Критерий закрытия |
|---|---|---|---|
| A01 | P0 | mcp/src/skills/router.js: mojibake RU, запрос «дракон анимация» выбрал 0 профильных скиллов, EN распознал character/animation | RU/EN эквивалентные маршруты; тесты кодировки и словоформ |
| A02 | P0 | Router направляет fix Python bug в Blender вместо инженерной отладки | Явные домены engineering/research/3D/Roblox/data; тесты смешанных и неоднозначных задач |
| A03 | P0 | mcp/src/registry.js validateArgs проверяет только required; принимает строку вместо integer, вне диапазона и extra keys | Полная валидация заявленной JSON Schema; invalid input не достигает handler |
| A04 | P0 | engine/ark-universal-2.1.0/runtime/ark_production21.py release_gate принимает самодекларированный отчёт для одного требования | Независимый измеритель и проверяемый provenance, привязка к входам/выходам, негативные тесты |
| A05 | P0 | 13 из 34 required требований без operation mapping | Каждое применимое требование имеет проверяемый контракт; непроверенное = BLOCKED/NOT_TESTED |
| A06 | P0 | mcp/src/blender/py отсутствует: review.py, qa.py, export_blend.py, reimport.py | Реальные реализации или явный отказ; isolated Blender E2E |
| A07 | P1 | Blender Bridge регистрирует 4 из 10 предусмотренных маршрутов; остальные отключены | Согласовать публичные возможности и реальные backend; не включать незавершённые |
| A08 | P1, гипотеза риска | mcp/src/core/tasks.js: recovery проверяет PID без достаточной идентификации процесса | Воспроизвести PID/restart/orphan риск на безопасных fixtures; устойчивые receipts |
| A09 | P1 | Исторические runtime-диспетчеры/копии и неоднородные контракты | Единый активный API; legacy compatibility только при доказанной необходимости |
| A10 | P1 | Ограничения путей — application checks, не OS sandbox | Чёткая модель доверия; проверить OAuth, разрешения, границы доступа, ограничение процессов |
| A11 | P1 | CI только smoke; wrappers скиллов зависят от необязательных upstream | Сквозные тесты чистой установки; честное обнаружение доступности |
Все A01–A07 подтверждены свежим повторным аудитом опубликованного кода. A08–A11 требуют углубления. Старые ARK-001..008: добавлены негативные регрессии; не считать исправление независимой полной аттестацией.

## План работ (строго по приоритетам; без повышения версии)
| Этап | Состояние | Обязательный результат |
|---|---|---|
| 0. Фиксация правил и baseline | DONE — правила записаны | AGENTS.md, эта память, локальная блокировка обычного git push, исходная точка Git |
| 1. Полный повторный аудит | IN_PROGRESS | Инвентаризация каждого собственного runtime/MCP/skill файла, зависимостей, входов/выходов, dead code, дубликатов, контракта, безопасности, вычислительной логики и тестов. Findings с file:line, severity, воспроизведением, expected/actual и приоритетом. Отдельно vendor/лицензии. Не заявлять ручной построчный аудит без факта. |
| 2. Контракты и маршрутизация | IN_PROGRESS — A01–A03 PASS; A09 единый реестр и базовый контракт PASS, полная миграция pending | Сначала A01–A03; строгие schemas, RU/EN и domain routing, негативные/позитивные тесты. Затем единый диспетчер и jobs/results/errors, план миграции legacy. |
| 3. Верификация и оркестрация | IN_PROGRESS — A04/A13 fail-closed; A14 replay and A08 direct-child targeted PASS; A22 targeted PASS; full emergency-stop scope pending | A04–A05, кеш и hashes, provenance, scope, проверка stale/duplicate/forged reports; cancel/retry/restart/recovery/timeout; независимые артефакты. |
| 4. Безопасность | IN_PROGRESS — A30–A46 targeted PASS; native limits and file integrity verified; remaining indirect backends/state/concurrency pending | Threat model, local-only default, OAuth/HTTP/stdio, tool permissions, секреты, root/realpath, privileged execution, race conditions, ресурсы, emergency stop. Не обещать OS sandbox без реальной изоляции. |
| 5. Реальные адаптеры | IN_PROGRESS — bounded Blender GLB/render E2E PASS; bridge and Studio pending | A06–A07: комплектность Blender, headless и безопасный live, render/QA/FBX/glTF/reimport; отдельные Roblox fixtures, skinning/animation/play; capability inventory and explicit blocked features. |
| 6. Математика и качество | IN_PROGRESS — bounded kernel guards and probes | Геометрия/SDF/топология/IK/rig/animation/physics/materials: единицы, координаты, конечные значения, вырожденные случаи, точность, столкновения, ресурсы, эталонные задачи. Строгие измерения и фактическое visual review. |
| 7. Установка и поставка | IN_PROGRESS — dependency metadata only | Чистая Windows, независимые окружения, закреплённые зависимости, SBOM/лицензии, EN/RU docs, CI, журнал ограничений. Решение о лицензии — владельцу. |
| 8. Измеримый эффект | TODO | A: модель без инструментов; B: MCP; C: MCP+skills; D: полный ARK. Одинаковая модель, задания, бюджет, несколько повторов, blind review где возможно. Метрики: успех, качество, время, токены, RAM, ошибки/исправления. Не придумывать результаты. |
| 9. Приёмка 0.1 | TODO | Все согласованные gates пройдены, критические дефекты закрыты, documented limitations. Отчёт и локальный diff владельцу; только отдельное разрешение позволяет публикацию. |

### Следующий конкретный шаг
Продолжить этап 1: ручной семантический аудит по реестру docs/audit/module-inventory.json, в первую очередь release_gate, runtime dispatcher, task recovery и безопасность. A01–A03 исправлены в проверенных сценариях; тесты и ограничения в docs/audit/PASS-01.md. Pass 02: A04/A13 блокируют ложное verified; A05 описаны все 34 контракта, 5 частичных проверок, полных верификаторов нет. A15–A17 исправлены в проверенных сценариях. Pass 03: A14 отклоняет подмену кэша через повторное вычисление; A08/A18–A21 targeted PASS; A22 OPEN P0 — реальный descendant переживает отмену родителя. Pass 04: A22 targeted PASS — Windows Job Object, atomic assignment, native drain, real manager restart and launch identity recovery; полная security acceptance не завершена. Pass 05: A09 единый активный реестр 165 маршрутов, структурный JSON контракт, граф preflight, atomic report, MCP job hash; targeted PASS, семантические схемы/полная миграция остаются открытыми. Pass 06: A10 auth/path/backup targeted PASS, A30–A39. Pass 07: A40–A46 targeted PASS; backup integrity, staged archive/patch, native job limits, limited OAuth profile, new-directory ACL. Pass 08: A47–A55 targeted PASS. Next broad pass per STAGE_ACCEPTANCE.md: 40 routes without lexical test references and actual coverage of remaining 125; missing bridge helpers A06/A07, rig/skin/Studio, persistent terminals and indirect backends, concurrency/state migration, independent full verifiers, clean install/licensing. Не менять GitHub.

## Release gate — минимальная приёмка
- Чистая установка на поддерживаемой Windows, без персональных путей, с точными зависимостями.
- Все публичные инструменты имеют реализацию, строгие контракты и проверяемые ошибки; неготовые не объявляются готовыми.
- RU/EN маршрутизация и реальное чтение применимых скиллов.
- Независимые тесты жизненного цикла jobs, cancellation/recovery и безопасной работы с файлами.
- Нет известных незакрытых критических дефектов в заявленном scope; проведён security/license review.
- Blender и Roblox E2E для каждой заявленной production-возможности или честное исключение из scope.
- Доказательства реального качества и эффект ARK в сравнительном бенчмарке; у 3D отдельно техническая и визуальная приёмка.
- Понятные README, install, examples, tests, limitations, SBOM, license notices, reproducible CI.
- Одобрение владельца на release и отдельно на push. До этого локальная разработка.

## Журнал
- 2026-12-03: зафиксирована зрелость 0.1.0-alpha, запрет удалённых изменений, план повторного аудита и правила preflight. Исторический тег не переименован. Исходники runtime и живой MCP не изменяются на этом этапе.
- Шаблон следующей записи: дата; этап/ID; commit или локальный diff; файлы; команда и результат теста; evidence path/hash при необходимости; blockers; следующий шаг. Не хранить токены, приватные данные или непроверенные PASS.

- 2026-12-03 — Pass 01: 370 файлов / 308 уникальных; сохранён структурный реестр и граф импортов docs/audit/module-inventory.json. A01–A03 targeted PASS (до 4/18, после 24/24), A12 исправлен лимит первого скилла. 45/45 skill tests с проверенным upstream, 160 схем скомпилированы, MCP-job PASS, 8/8 hardening. AJV 8.20.0 уже был транзитивной зависимостью. Локальный CI расширен. Полный семантический аудит не завершён; A04–A11 и унификация runtime остаются открыты. Изменения только локальные, версия и живой сервер не изменены.

- 2026-12-03 — Pass 02: docs/audit/PASS-02.md. 5 новых воспроизведённых дефектов A13–A17. A04/A13/A15/A16/A17 targeted PASS, A14 OPEN P0; A05 все 34 контракта, 0 verified / 5 partial / 29 blocked. 10/10 новых тестов, 87/87 актуальная suite, 367/367 суммарных regression executions, MCP smoke PASS. Полный аудит и release gate не завершены. Следующий шаг: доверие к cache, recovery, legacy dispatch, security; затем адаптеры. Никаких удалённых изменений.

- 2026-12-04 — Pass 03: docs/audit/PASS-03.md. A14 replay вместо доверия checkpoint; A08 runner-bound heartbeat/receipt и direct-child control, A18–A21 исправлены в проверенных сценариях. A22 OPEN P0: отдельный дочерний процесс пережил отмену родителя, reproducer mcp/tests/task-descendant-probe.mjs. 89/89 текущая Python suite, 12/12 release audit, 13/13 deep21, 11/11 task audit, 24/24 contracts, MCP smoke PASS. State directory trusted, no full process-tree isolation; не считать emergency stop готовым. Следующий шаг A22, затем A09/A10 и A06/A07. Локально, без push и изменения версии.

- 2026-12-04 — Pass 04: docs/audit/PASS-04.md. A22 original FAIL -> PASS; нативный Windows Job Object с атомарным включением runner до исполнения и подтверждением active=0; job-containment 5/5, task-audit 11/11, MCP smoke PASS, contracts 24/24. Проверены crash supervisor, нормальный выход, invalid launch, missing launch identity и реальный exit/recovery менеджера. Только managed Windows jobs; pause/resume direct child, state trusted, внешние брокеры/legacy/другие backend не подтверждены. Следующий этап A09, затем A10 и A06–A07. Без push, смены версии или живого MCP.

- 2026-12-04 — Pass 05: docs/audit/PASS-05.md, docs/JOB_CONTRACT.md. A09/A23–A29 targeted PASS: 165 explicit routes, no fallback legacy dispatcher, strict JSON preflight, distinct report/mesh, graph prevalidation, exclusive atomic report, bound MCP job hash, worker report verdict, autoexec flag before loading source. 17/17 contract tests, 106/106 active Python, 386/386 seven-suite executions, actual MCP smoke and 24/24 MCP contracts PASS, isolated Blender compute_probe PASS 5.4 Alpha. Full semantic schemas, all routes/worker E2E, multi-artifact transactions and security still open. Следующий шаг A10, затем A06/A07. Локально, без push/повышения версии.

- 2026-12-04 — Pass 06: docs/audit/PASS-06.md, mcp/SECURITY.md. A30–A39 targeted corrections: canonical deny/path checks, recursive protection, strict PKCE/client/resource, hashed OAuth grants, owner-only panel, minimal OAuth tool profile, session binding, metadata audit and await backup. 24/24 security unit and 12/12 real local HTTP tests, contracts 24/24, portable skills 40/40, TaskManager 11/11, active Python 106/106. Future deployment requires reauthorization/config review; live config untouched. A10 IN_PROGRESS: next execution/resource/state and indirect file security before A06/A07. No push or version change.

- 2026-12-04 — Pass 07: docs/audit/PASS-07.md, docs/audit/STAGE_ACCEPTANCE.md. A40–A46 targeted PASS: actual backup/restore and corruption refusal, bounded ZIP/TAR, staged checked patch, job wall time/log limits, native process/memory/CPU configuration readback, actual memory/process denial, reviewed OAuth profile, external MCP opt-in, private-directory ACL. File integrity 17/17, resources 6/6, ACL 2 checks, security 25/25, HTTP 13/13, contracts 24/24, skills 40/40, task 11/11, containment 5/5, descendant PASS, Python 106/106, isolated MCP-job PASS (156 base tools). Four stages remain IN_PROGRESS until all original criteria verified; no lowering gates. Existing state/backup migration not run. Next indirect access and remaining stage gates. No push/version change.

- 2026-12-04 — Pass 08: docs/audit/PASS-08.md, CURRENT_INVENTORY.json, inventory_current.py. A47–A55 targeted corrections; indirect 16/16, broad 8/8, 165 extra / 159 required structural subtests; 242/242 Python/JS syntax; 394/394 Python executions; actual isolated Blender render/GLB/QA and MCP-job PASS. Release gate 0 verified / 8 partial / 26 blocked. No green stage except 0 until full criteria. No push or version changes.

- 2026-12-04 — Pass 09 record restored: docs/audit/PASS-09.md; 20/20 route fixtures, 5/5 multi-manager, 2/2 concurrency pipeline, 6/6 execution boundary, local active Python 136/136. Pass 10: docs/audit/PASS-10.md. Clean-source Windows setup PASS (436 files, 13 Python/97 npm packages), pip check, smoke, 67/67 portable Python, real registry job and actual SDK stdio PASS, full npm test PASS. Added portable test runner and pinned four transitive dependencies; original gates unchanged. Working alpha preview for evaluation, not stable. No push/version or license change. Next: owner review and explicit publication decision; outstanding full stage gates remain open.

- 2026-12-04 — Owner explicitly authorized one push of the tested alpha to origin/main. Historical tags, license and version identifiers unchanged. Original full-stage criteria remain open. Future remote writes still require separate authorization.

- 2026-12-11 — Stage 8 preparation only: `docs/benchmarks/evaluator/verify_trial_inputs.py` compares staged bytes with the frozen brief and a schedule regenerated from a separate seed. `python -B -m unittest discover -s docs/benchmarks/evaluator`: 22/22 on isolated Python 3.12 synthetic controls. Comparison NOT_RUN; still need independent workspace isolation, budget metering and private camera calibration before trials.

- 2026-12-12 — Stage 8 operator smoke only: `python -B docs/benchmarks/evaluator/blender_glb_controls.py` twice on Blender 4.3.2. Four GLBs independently reimported per run: complete passed; slot web, cup cap and missing tab changed only the expected 5, 9 and 3 hits respectively. Eight file hashes matched across runs. Evaluator unittest discovery 25/25 on Python 3.12. Geometry extraction only; no private camera, visual evaluation or participant sessions. Comparison NOT_RUN.

- 2026-12-12 — Stage 8 operator-only budget rehearsal: `docs/benchmarks/evaluator/trial_budget.py` checks synthetic admissions and receipts against cumulative token and elapsed-time limits. Isolated Python 3.12 `python -B -m unittest discover -s docs/benchmarks/evaluator`: 33/33 including 8 budget tests. Comparison NOT_RUN; no provider requests, live metering, cancellation, isolation or private camera verification.

- 2026-12-12 — Native Blender `cloth_pattern` only: validate panel-local pins and matching initial/UV counts before mesh assembly. Headless Blender 4.3.2, two triangles, 12 frames: cross-panel pins A[4] and B[-2] bound the other panel on the previous worker; both now fail before scene/report output. Reopening valid scenes confirmed cloth group weights, UVs and free-tip motion. Portable tests cover assembly, not Blender or visual quality. No change to the CPU solver or stage status.

- 2026-12-12 — Stage 5, trusted skinned GLB handoff only: `python tools/blender_handoff/run.py --demo --out ../ark-ribbon-check` on Blender 4.3.2. Fresh import of the two-bone ribbon (8 triangles) at frames 1/7/13→0/6/12: max world-position error 2.46e-7 Blender units, weight error 0. Rechecking all 13 frames via `--blend`: 4.30e-7 maximum. Separate static, rigid-only and mismatched preserve-volume controls failed as expected. Portable tests do not run Blender. No rendered appearance, Studio or full-stage claim.

- 2026-12-12 — Stage 5 motion QA only: standalone `tools/motion_physics` checks sampled segment masses, support, marker drift and swept body capsules. Python 3.12 discovery: 41/41. `python -B tools/motion_physics/blender_smoke.py --out ../ark-motion-blender` on Blender 4.3.2: eight original controls met expectations. A 15 cm inter-frame overlap at 10.5 and a short detour with 5 cm sampled overlap failed; the separately authored correction cleared a 1 cm buffer without moving any locked sample or planted marker. The load shifted COM 10 cm beyond support; 3 cm slip failed separately. Stepped and eased motion returned UNKNOWN. Not an automatic solver, dynamic simulation or mesh guarantee. Next: check deformed surfaces and curved paths independently.
