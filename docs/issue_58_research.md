# Issue #58: исследование падения Join после Restore Materials

Дата исследования: 2026-12-31.

Issue: https://github.com/mrven/Blender-Texel-Density-Checker/issues/58

## Статус

Падение и повреждение material indices **не воспроизведены на macOS**. Изменения в логику аддона не вносились. Следующий этап — проверка на Windows 11 или анализ `.blend`-файла от автора репорта.

Исследование выполнялось в ветке `update-2026-1`, базовый HEAD `c64a33e`. Локальная разработческая версия аддона — 2026.1.0. Код `CheckerRestore` совпадает с релизом 2026.1.1, указанным в репорте.

## Окружение из репорта

- Windows 10 (10.0.19041).
- Blender 5.2.0 LTS, hash `fbe6228777e7`.
- Texel Density Checker 2026.1.1 из Blender Extensions, Python-only.
- Падение `EXCEPTION_ACCESS_VIOLATION`, чтение по нулевому адресу.
- Вершина стека: `blender::ed::mesh::join_objects_exec`.
- Crash log: https://github.com/user-attachments/files/32426153/blender.crash.txt

По описанию автора, падение происходит, если чистый объект выбран первым и является активным, а восстановленный объект добавлен в выделение как источник для Join. Обратный порядок выбора не приводит к такому же падению.

## Исследуемый код

Файл `texel_density/viz_operators.py`:

- `CheckerAssign` сохраняет исходные `face.material_index` в `obj.td_settings`, добавляет `TD_Checker` и назначает его всем граням через `bpy.ops.object.material_slot_assign()`.
- `CheckerRestore` восстанавливает сохранённые индексы через BMesh, очищает `td_settings`, затем удаляет материалы с `is_td_material` через `obj.data.materials.pop(index=i)` в обратном порядке.

C++ backend в этом сценарии не участвует. Разделение на Python-only и сборку с C++ модулем не влияет на исследуемую последовательность.

## Базовый сценарий

1. Создать два независимых куба с разными материалами.
2. Выделить только первый объект.
3. Выполнить `bpy.ops.object.texel_density_material_assign()`.
4. Выполнить `bpy.ops.object.texel_density_material_restore()`.
5. Снять выделение, выбрать чистый объект первым и сделать активным.
6. Добавить восстановленный объект в выделение.
7. Выполнить `bpy.ops.object.join()`.
8. Проверить 12 итоговых полигонов и допустимость всех material indices.

Дополнительно проверялись material slots, `polygon.material_index`, `active_material_index`, содержимое `td_settings`, материалы и индексы после Join.

Базовый сценарий успешно прошёл в background mode на:

- Blender 3.6.9;
- Blender 4.0.2;
- Blender 4.2.9 LTS;
- Blender 4.5.2 LTS;
- Blender 5.0.0 RC;
- Blender 5.2.0 LTS (официальная macOS arm64-сборка, точный hash из репорта);
- Blender 5.2.6 LTS;
- Blender 5.3.1.

На точной 5.2.0 сценарий также выполнен в графическом режиме: Assign, Restore и Join завершились успешно.

После Restore во всех базовых запусках:

- оставался только исходный материал;
- все face indices равнялись `0`;
- `active_material_index = 0`;
- `td_settings` был пуст.

После Join получалось 12 полигонов и два материала, все индексы были допустимы.

## Расширенная матрица состояний

На точной Blender 5.2.0 и на Blender 5.2.6 дополнительно проверены:

1. Несколько исходных материалов и ненулевые face/active indices.
2. Пустой material slot.
3. Слоты со связью `OBJECT` и `DATA`.
4. Предварительное ручное назначение материала через `bpy.ops.object.material_slot_assign()` в Edit Mode, как отмечено в crash log.
5. Два объекта с общими mesh data, оба выделены при Assign/Restore.
6. Общие mesh data, но при Assign/Restore выделен только один объект.
7. Восстановленный объект активен при Join, то есть обратный порядок выбора.

Все 14 запусков завершились успешно. После Restore состав материалов и исходные face indices совпали с ожидаемыми, включая пустые слоты и объектные связи. Невалидных индексов и падений не было.

## Наблюдения по crash log

Перед `texel_density_material_assign` в журнале есть ручная последовательность:

- вход в Edit Mode;
- `bpy.ops.mesh.reveal()`;
- `bpy.ops.mesh.select_all(action='SELECT')`;
- `bpy.ops.object.material_slot_assign()`;
- выход из Edit Mode.

Этот вариант был включён в расширенную матрицу и не вызвал повреждения на macOS.

В исходнике Blender 5.2.0 `join_materials` в `source/blender/editors/mesh/mesh_join.cc` ограничивает входные face indices диапазоном доступных слотов через `std::clamp`. Поэтому одного предположения о вышедшем за границы `polygon.material_index` недостаточно для объяснения null pointer в Join. Возможны несогласованность object/mesh material arrays, платформенное поведение удаления слота или другое состояние исходного `.blend`, но это не подтверждено.

## Возможные upstream-исправления Blender

Найдены связанные по теме исправления активного material index:

- https://github.com/blender/blender/commit/5e41f0d833f951c8d201d93b44d7192e64d1da28 — санитаризация `obt` вместо `ob` при shared object data и дополнительные bounds checks.
- https://github.com/blender/blender/commit/ca58a34b832814ce1f55312ce4f11198f2584c52 — дополнительные bounds checks для material slot operations.

Они датированы 19–20 сентября 2026 и совпадают по времени с репортом. Однако эти патчи не изменяют `mesh_join.cc`, а локальное воспроизведение отсутствует. **Нельзя считать их доказанной причиной или решением #58.**

## Что нужно сделать на Windows 11

1. Проверить точную Blender 5.2.0 и Python-only аддон 2026.1.1 на новом файле с двумя кубами.
2. Повторить базовый сценарий с чистым активным объектом при Join.
3. После Restore, ещё до Join, записать для каждого объекта:
   - имена и порядок material slots;
   - `slot.link` и `slot.material`;
   - `len(obj.data.materials)`;
   - `active_material_index`;
   - все `polygon.material_index`;
   - сохранённые `obj.td_settings`;
   - `obj.data.as_pointer()` для обнаружения shared mesh data.
4. Если есть падение, сравнить тот же сценарий на 5.2.3+ и текущем патч-релизе 5.2.x.
5. Запросить у автора репорта `.blend` непосредственно перед Join, если чистый сценарий на Windows не воспроизведётся.
6. Вносить исправление только после обнаружения конкретного повреждённого состояния. Не нормализовать индексы вслепую: это может скрыть симптом и изменить корректное восстановление материалов.

## Временные файлы

Во время исследования использовались одноразовые сценарии, журналы и официальный образ `blender-5.2.0-macos-arm64.dmg`. После оформления этого отчёта временные файлы удалены. Сценарии необходимо создать заново по описанным выше проверкам при продолжении работы в новой сессии.
