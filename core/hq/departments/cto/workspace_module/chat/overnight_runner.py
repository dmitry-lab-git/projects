"""Автономный цикл работы агента на N циклов с дисковой памятью и индексацией."""
from __future__ import annotations

import logging
import time
from typing import Callable, Optional

from agent_runner import run_agent
from session_store import ContextStore, SessionLogger
from workspace_module.chat.disk_memory import archive_overflow, rebuild_index
from workspace_module.chat.history_manager import HistoryManager

def ask_overnight(question: str) -> str:
    logging.warning("Автономный режим: автоответ на вопрос (%s)", question)
    return (
        "Автономный режим без оператора: выбери самый безопасный и модульный "
        "вариант в рамках правил (лимит 200 строк на файл, ROOTS, запись заметок "
        "в .cto_agent/memory/notes/) и продолжай работу."
    )

def _build_cycle_prompt(cycle: int, max_cycles: int, base_task: str, index_md: str) -> str:
    rules = (
        "ПРАВИЛА ДОЛГОВРЕМЕННОЙ ПАМЯТИ И ВЫПОЛНЕНИЯ:\n"
        "1. Сохраняй промежуточные выводы и изученные факты в атомарные файлы "
        "`.cto_agent/memory/notes/<тема>.md` через `write_file` (до 150 строк на файл) "
        "и обязательно обновляй `.cto_agent/memory/notes/PROGRESS.md` (что сделано и следующий шаг).\n"
        "2. Чтобы вспомнить прошлые выводы или найти данные в документации, используй "
        "`run_shell` с командой `rg -n -i \"<запрос>\" .cto_agent/memory docs`.\n"
        "3. Вызывай СТРОГО ОДИН JSON-инструмент за один ответ (не склеивай два write_file подряд) и не имитируй теги `[Результат инструмента tool]`.\n"
        "4. Соблюдай лимит до 200 строк на любой создаваемый .py/.md файл.\n"
        "5. Как только задача ПОЛНОСТЬЮ выполнена и итоговый файл записан, напиши в конце ответа тег [TASK_COMPLETE] без вызова инструментов для досрочного завершения цикла."
    )
    header = f"{index_md}\n\n{rules}"
    if cycle == 1:
        return f"{header}\n\nОСНОВНАЯ ЗАДАЧА:\n{base_task}"
    return (
        f"{header}\n\nАвтономный цикл #{cycle}/{max_cycles}.\n"
        f"ОСНОВНАЯ ЗАДАЧА: {base_task}\n"
        "Прочитай `.cto_agent/memory/notes/PROGRESS.md` (если есть) и продолжай выполнение "
        "следующего шага без вопросов пользователю."
    )

def execute_overnight_cycles(
    question: Optional[str],
    call: Callable[[str], Optional[str]],
    history: list,
    hm: HistoryManager,
    ctx_store: ContextStore,
    logger: SessionLogger,
    on_event: Callable[[dict], None],
    max_cycles: int,
    step_limit: int,
    sleep_on_error: float = 65.0,
) -> list:
    """Запускает N автономных циклов с дисковой ротацией памяти без потерь."""
    base_task = (question or "").strip() or (
        "Развивай инфраструктуру технического департамента в workspace_module/ "
        "(лимит 200 строк на файл)."
    )
    print(f"\n[AUTO] Старт автономного режима на {max_cycles} циклов.\nЗадача: {base_task}")
    stagnant_streak = 0
    last_answer = ""

    for cycle in range(1, max_cycles + 1):
        history = archive_overflow(history, keep_last=4)
        index_md = rebuild_index()
        prompt = _build_cycle_prompt(cycle, max_cycles, base_task, index_md)
        logger.log("overnight_cycle_start", cycle=cycle, max_cycles=max_cycles)

        try:
            out = run_agent(
                prompt, call, history=history, on_event=on_event,
                max_steps=step_limit, ask_user=ask_overnight,
            )
        except KeyboardInterrupt:
            print("\n[AUTO] Автономный режим остановлен пользователем.")
            break
        except Exception as exc:
            logging.exception("Сбой на цикле #%s: %s", cycle, exc)
            logger.log("exception", cycle=cycle, error=str(exc))
            time.sleep(sleep_on_error)
            continue

        if out["status"] == "ok":
            history = archive_overflow(out["history"], keep_last=4)
            ctx_store.save(history)
            ans = (out.get("answer") or "").strip()
            logger.log("assistant_answer", cycle=cycle, answer=ans, steps=len(out["steps"]))
            print(f"\n[Цикл {cycle}/{max_cycles}] Агент: {ans}")

            if "[TASK_COMPLETE]" in ans:
                print("\n[AUTO] Агент подтвердил завершение задачи ([TASK_COMPLETE]). Выход из цикла.")
                break
            if not out["steps"]:
                stagnant_streak += 1
                if stagnant_streak >= 2:
                    print("\n[AUTO] Остановка: 2 цикла подряд без вызова инструментов.")
                    break
            else:
                stagnant_streak = 0
            last_answer = ans
            time.sleep(8.0)
        else:
            if out["status"] == "cancelled":
                print("\n[AUTO] Прервано пользователем (Ctrl+C). Возврат в чат.")
                break
            history = archive_overflow(out.get("rollback_history", history), keep_last=4)
            logger.log("turn_aborted", cycle=cycle, status=out["status"])
            print(f"\n[Цикл {cycle}/{max_cycles}] Ход прерван ({out['status']}).")
            if out["status"] in ("model_error", "loop"):
                time.sleep(sleep_on_error)

    rebuild_index()
    print("[AUTO] Автономный блок завершён. Возврат в интерактивный чат.")
    return history
