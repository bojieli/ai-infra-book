# AI-инфраструктура изнутри

## Количественный анализ и проектирование систем

Русский перевод: community edition, организованный [@ilkruglov](https://github.com/ilkruglov). Неофициальное издание сообщества книги Боцзе Ли (Bojie Li) **AI Infra in Depth: Quantitative Analysis and System Design**.

[**Скачать полную книгу в PDF**](https://raw.githubusercontent.com/ilkruglov/ai-infra-book/main/book-ru/dist/AI-Infra-in-Depth-RU.pdf) · [Открыть PDF на GitHub](dist/AI-Infra-in-Depth-RU.pdf)

Предисловие и 12 глав: 981 страница, 497 рисунков и 131 таблица.

Основной формат для чтения — PDF. Markdown ниже служит также исходником для сборки: часть относительных ссылок на источники и другие главы сохраняет пути оригинала и не открывается непосредственно на GitHub. При сборке PDF такие ссылки преобразуются в ссылки на зафиксированную версию исходного репозитория.

## О книге

Книга о том, как устроена инфраструктура для инференса и обучения AI-моделей: от архитектуры модели и отдельного ускорителя до суперузлов, сетей центров обработки данных и совместной работы устройств и облака. Акцент — на количественных оценках, ограничениях ресурсов и выборе системных решений. В главах есть расчёты, упражнения и эксперименты.

## Содержание

[Предисловие](book/preface.md)

1. [Первое знакомство с AI Infra](book/chapter1.md)
2. [Архитектура модели](book/chapter2.md)
3. [Нагрузки инференса и обучения](book/chapter3.md)
4. [Архитектура ускорителей](book/chapter4.md)
5. [Операторы и среда выполнения](book/chapter5.md)
6. [Суперузлы](book/chapter6.md)
7. [Сети центров обработки данных](book/chapter7.md)
8. [Оптимизация инференса](book/chapter8.md)
9. [Распределённый инференс](book/chapter9.md)
10. [Системы обучения](book/chapter10.md)
11. [Планирование ресурсов и среда выполнения](book/chapter11.md)
12. [Совместная работа устройств, периферии и облака](book/chapter12.md)

Для проверки упражнений к главам 1–3 автор публикует [ответы](https://github.com/bojieli/ai-infra-book/blob/006d75a73f73f59dbb8c53f69cbee9af2ae9f1e6/research/ch01-03-model-led-rewrite-2026-09-10/exercise-answers.md) и [промежуточные значения](https://github.com/bojieli/ai-infra-book/blob/006d75a73f73f59dbb8c53f69cbee9af2ae9f1e6/research/ch01-03-model-led-rewrite-2026-09-10/exercise-values.json). Для главы 4 доступны [расчёт расписания](https://github.com/bojieli/ai-infra-book/tree/006d75a73f73f59dbb8c53f69cbee9af2ae9f1e6/experiments/ch04/04-04) и [практикум по оптимизации матричного умножения на CPU](https://github.com/bojieli/ai-infra-book/tree/006d75a73f73f59dbb8c53f69cbee9af2ae9f1e6/skills/kernel-runtime-analysis/examples).

После главы 12 можно продолжить изучение инференса на телефонах и одноплатных системах по [Introduction to Machine Learning Systems](https://mlsysbook.ai/vol1/). Для микроконтроллеров автор рекомендует [учебник по Arm Cortex-M](https://www.arm.com/resources/education/books/efficient-embedded-systems-nucleo) и [лабораторные TinyML](https://github.com/tinyMLx/courseware).

## О русском издании

Издание содержит редакционные уточнения; отступления от оригинала явно помечены и сопровождаются обоснованием.

Перевод и отдельная проверка по исходнику выполнены с помощью GPT-5.6. Подписи к иллюстрациям переведены на русский; схемы и графики в PDF сохраняют векторную форму, а исходные растровые изображения — своё разрешение. Формулы, числовые данные таблиц и сноски проверены; сведения о сборке и проверках находятся в каталоге [verification](verification/).

Это не официальный перевод автора и не замена профессиональной редактуре. Если заметите неточность, [сообщите об ошибке](https://github.com/ilkruglov/ai-infra-book/issues), указав главу или страницу PDF и фрагмент текста.

## Оригинал и лицензия

Автор оригинала — **Боцзе Ли (Bojie Li)**. [Исходный репозиторий](https://github.com/bojieli/ai-infra-book). Перевод подготовлен по [зафиксированной версии оригинала](https://github.com/bojieli/ai-infra-book/tree/006d75a73f73f59dbb8c53f69cbee9af2ae9f1e6).

Книга распространяется по лицензии [Apache License 2.0](LICENSE). Авторские права и сведения о сторонних материалах сохранены в [NOTICE](NOTICE); лицензии используемых шрифтов — в [licenses](licenses/).

## Сборка и проверки

Каталог `book-ru` содержит самостоятельное русское издание: исходники и иллюстрации в `book/`, сборщик в `scripts/`, тесты в `tests/`, готовый PDF в `dist/`. Сборка не изменяет другие языковые версии и не требует загрузки исследовательских наборов данных оригинала.

Требования: Python 3.12, uv, Pandoc, XeLaTeX, Poppler (`pdfinfo`, `pdftotext`, `pdffonts`) и MuPDF (`mutool`, для тестов). Для XeLaTeX нужны пакеты из `book/preamble.tex`, включая русскую поддержку Babel; в Debian/Ubuntu это пакеты `texlive-xetex`, `texlive-latex-extra`, `texlive-lang-cyrillic`, `fonts-paratype`, `fonts-noto-core`, `fonts-dejavu-core`, `poppler-utils`, `mupdf-tools` и `pandoc`.

Из корня репозитория:

```bash
cd book-ru
uv sync --frozen
uv run pytest -q
uv run python scripts/build_pdf.py --full
```

Сборщик создаёт PDF и JSON-манифест в `.tmp/pdf-build/`; опубликованный файл в `dist/` автоматически не перезаписывается. Отчёты в `verification/` относятся к указанным в них версиям и контрольным суммам; `verification/pdf.json` описывает опубликованный PDF. Для повторной проверки по оригиналу потребуется отдельно подготовить его исходники; обычная сборка PDF использует только файлы этого каталога. Русское издание подключено к общей CI-сборке: после обновления `main` рабочий процесс публикует русский PDF и EPUB в GitHub Release, а сайт доступен по адресу `/ru/`.
