import pytest

from app.knowledge.models import DeviceType
from app.nlu.entities import Command, EntityExtractor, YesNo
from app.nlu.intents import Intent, classify


@pytest.mark.parametrize(
    ("text", "code", "known"),
    [
        ("у меня ошибка о ц один", "OC1", True),
        ("на экране OC1", "OC1", True),
        ("пишет оц один и не сбрасывается", "OC1", True),
        ("ошибка о у один", "OU1", True),
        ("горит ос1", "OC1", True),  # кириллица вместо латиницы
        ("ошибка перегрузка по току при разгоне", "OC1", True),
        ("ошибка пэ аш эл", "PHL", True),
        ("ошибка е эр эр ноль семь", "ERR07", False),  # нет в базе, но явно код
        ("здравствуйте у меня вопрос", None, False),
        ("у меня частотник в цехе", None, False),
    ],
)
def test_error_code(extractor: EntityExtractor, text: str, code: str | None, known: bool) -> None:
    ent = extractor.extract(text)
    assert ent.error_code == code
    assert ent.error_code_known is known


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("что за параметр пэ ноль точка ноль один", "P0.01"),
        ("параметр P0.11", "P0.11"),
        ("параметр ноль двенадцать", "P0.12"),
        ("параметр ноль точка одиннадцать", "P0.11"),
    ],
)
def test_parameter(extractor: EntityExtractor, text: str, number: str) -> None:
    assert extractor.extract(text).parameter == number


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("да", YesNo.YES),
        ("Да, верно", YesNo.YES),
        ("готово", YesNo.YES),
        ("нет", YesNo.NO),
        ("не помогло", YesNo.NO),
        ("не получилось", YesNo.NO),
        ("все равно не получается", YesNo.NO),
        ("ошибка не сбрасывается", YesNo.NO),
        ("не знаю", YesNo.DONT_KNOW),
        ("а где это", None),
    ],
)
def test_yes_no(extractor: EntityExtractor, text: str, expected: YesNo | None) -> None:
    assert extractor.extract(text).yes_no == expected


@pytest.mark.parametrize(
    ("text", "cmd"),
    [
        ("соедините с оператором", Command.OPERATOR),
        ("дайте живого человека", Command.OPERATOR),
        ("повторите пожалуйста", Command.REPEAT),
        ("еще раз", Command.REPEAT),
        ("помедленнее", Command.SLOWER),
        ("назад", Command.BACK),
        ("давайте сначала", Command.RESTART),
        ("пришлите схему", Command.SEND_SCHEME),
        ("подождите сейчас посмотрю", Command.WAIT),
        ("это бесполезно", Command.FRUSTRATION),
        ("до свидания", Command.GOODBYE),
    ],
)
def test_commands(extractor: EntityExtractor, text: str, cmd: Command) -> None:
    assert cmd in extractor.extract(text).commands


def test_device_and_power(extractor: EntityExtractor) -> None:
    ent = extractor.extract("частотник на пятнадцать киловатт")
    assert ent.device_type is DeviceType.VFD
    assert ent.power_kw == 15
    ent = extractor.extract("устройство плавного пуска семь с половиной кВт")
    assert ent.device_type is DeviceType.SOFT_STARTER
    assert ent.power_kw == 7.5


def test_series_alias_sets_type(extractor: EntityExtractor) -> None:
    ent = extractor.extract("серия демо упп")
    assert ent.series == "ESQ-DEMO-SS"
    assert ent.device_type is DeviceType.SOFT_STARTER


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("ошибка о ц один", Intent.ERROR_CODE),
        ("выдает какую-то ошибку", Intent.ERROR_CODE),
        ("двигатель не крутится", Intent.SYMPTOM),
        ("при включении выбивает автомат", Intent.SYMPTOM),
        ("как подключить датчик давления", Intent.WIRING),
        ("как настроить пуск с клеммника", Intent.SETUP),
        ("хочу сбросить на заводские", Intent.SETUP),
        ("что за параметр пэ ноль точка ноль один", Intent.PARAMETER_INFO),
        ("здравствуйте", None),
    ],
)
def test_intent(extractor: EntityExtractor, text: str, intent: Intent | None) -> None:
    assert classify(extractor.extract(text)) == intent
