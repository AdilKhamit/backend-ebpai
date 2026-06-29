from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    CustomerOrganization,
    Inspection,
    Prescription,
    Region,
    SupervisorObject,
    User,
)


@dataclass(frozen=True)
class RegionReference:
    id: str
    name: str
    center_latitude: float
    center_longitude: float
    zoom: int = 7
    aliases: tuple[str, ...] = ()
    kind: str = "region"


@dataclass(frozen=True)
class LocationReference:
    id: str
    name: str
    region_id: str
    latitude: float
    longitude: float
    zoom: int = 11
    aliases: tuple[str, ...] = ()
    kind: str = "city"


# Двухзначные региональные коды РК для номеров нового образца:
# 20 обозначений = 17 областей + Астана, Алматы, Шымкент.
REGION_REFERENCES: tuple[RegionReference, ...] = (
    RegionReference("01", "Астана", 51.1694, 71.4491, 9, ("Нур-Султан", "Нурсултан", "город Астана"), "city"),
    RegionReference("02", "Алматы", 43.2389, 76.8897, 10, ("Алма-Ата", "город Алматы"), "city"),
    RegionReference("03", "Акмолинская область", 53.2833, 69.3833, 7, ("Акмола", "Кокшетау"), "region"),
    RegionReference("04", "Актюбинская область", 50.2839, 57.1660, 7, ("Актобе", "Актюбинская"), "region"),
    RegionReference("05", "Алматинская область", 43.8840, 77.0680, 7, ("Алматы облысы", "Конаев", "Қонаев"), "region"),
    RegionReference("06", "Атырауская область", 47.0945, 51.9238, 7, ("Атырау",), "region"),
    RegionReference("07", "Западно-Казахстанская область", 51.2278, 51.3865, 7, ("ЗКО", "Уральск", "Орал"), "region"),
    RegionReference("08", "Жамбылская область", 42.9000, 71.3667, 7, ("Жамбыл", "Тараз"), "region"),
    RegionReference("09", "Карагандинская область", 49.8060, 73.0850, 7, ("Карагандинская", "Караганды облысы", "Караганда"), "region"),
    RegionReference("10", "Костанайская область", 53.2144, 63.6246, 7, ("Костанай",), "region"),
    RegionReference("11", "Кызылординская область", 44.8488, 65.4823, 7, ("Кызылорда", "Қызылорда"), "region"),
    RegionReference("12", "Мангистауская область", 43.6532, 51.1975, 7, ("Мангистау", "Актау"), "region"),
    RegionReference("13", "Туркестанская область", 43.2973, 68.2518, 7, ("Туркестан", "Южно-Казахстанская область", "ЮКО"), "region"),
    RegionReference("14", "Павлодарская область", 52.2873, 76.9674, 7, ("Павлодар",), "region"),
    RegionReference("15", "Северо-Казахстанская область", 54.8732, 69.1505, 7, ("СКО", "Петропавловск", "Петропавл"), "region"),
    RegionReference("16", "Восточно-Казахстанская область", 49.9484, 82.6275, 7, ("ВКО", "Усть-Каменогорск", "Оскемен"), "region"),
    RegionReference("17", "Шымкент", 42.3417, 69.5901, 10, ("Шымкент қаласы", "город Шымкент"), "city"),
    RegionReference("18", "Абайская область", 50.4111, 80.2275, 7, ("Абай", "Семей"), "region"),
    RegionReference("19", "Жетысуская область", 45.0156, 78.3739, 7, ("Жетысу", "Жетісу", "Талдыкорган"), "region"),
    RegionReference("20", "Улытауская область", 47.8043, 67.7144, 7, ("Улытау", "Жезказган", "Жезқазған"), "region"),
)

REGION_REFERENCES_BY_ID = {item.id: item for item in REGION_REFERENCES}


# Города нужны для поиска адреса. Они не создают новые regionId: выбранный город
# подставляет код своей области и точку города для карты.
LOCATION_REFERENCES: tuple[LocationReference, ...] = (
    LocationReference("astana", "Астана", "01", 51.1694, 71.4491, 11, ("Нур-Султан", "Нурсултан")),
    LocationReference("almaty", "Алматы", "02", 43.2389, 76.8897, 11, ("Алма-Ата",)),
    LocationReference("kokshetau", "Кокшетау", "03", 53.2833, 69.3833, 11),
    LocationReference("stepnogorsk", "Степногорск", "03", 52.3506, 71.8816, 11),
    LocationReference("kosshy", "Косшы", "03", 51.1102, 71.6494, 11, ("Қосшы",)),
    LocationReference("atbasar", "Атбасар", "03", 51.8066, 68.3597, 11),
    LocationReference("shchuchinsk", "Щучинск", "03", 52.9359, 70.1880, 11),
    LocationReference("aktobe", "Актобе", "04", 50.2839, 57.1660, 11, ("Актюбинск",)),
    LocationReference("khromtau", "Хромтау", "04", 50.2512, 58.4377, 11),
    LocationReference("alga", "Алга", "04", 49.9047, 57.3332, 11, ("Алға",)),
    LocationReference("kandyagash", "Кандыагаш", "04", 49.4694, 57.4191, 11, ("Кандьягач",)),
    LocationReference("emba", "Эмба", "04", 48.8266, 58.1442, 11),
    LocationReference("shalkar", "Шалкар", "04", 47.8333, 59.6000, 11),
    LocationReference("konaev", "Конаев", "05", 43.8840, 77.0680, 11, ("Қонаев", "Капчагай", "Капшагай")),
    LocationReference("talgar", "Талгар", "05", 43.3035, 77.2408, 11),
    LocationReference("esik", "Есик", "05", 43.3552, 77.4525, 11, ("Иссык", "Есік")),
    LocationReference("kaskelen", "Каскелен", "05", 43.2017, 76.6222, 11),
    LocationReference("zharkent", "Жаркент", "05", 44.1628, 79.9972, 11),
    LocationReference("atyrau", "Атырау", "06", 47.0945, 51.9238, 11),
    LocationReference("kulsary", "Кульсары", "06", 46.9531, 54.0198, 11),
    LocationReference("oral", "Уральск", "07", 51.2278, 51.3865, 11, ("Орал",)),
    LocationReference("aksay", "Аксай", "07", 51.1678, 52.9950, 11),
    LocationReference("taraz", "Тараз", "08", 42.9000, 71.3667, 11),
    LocationReference("shu", "Шу", "08", 43.5983, 73.7614, 11, ("Чу",)),
    LocationReference("karatau", "Каратау", "08", 43.1783, 70.4678, 11),
    LocationReference("zhanatas", "Жанатас", "08", 43.5667, 69.7500, 11),
    LocationReference("karaganda", "Караганда", "09", 49.8060, 73.0850, 12, ("Караганды",)),
    LocationReference("temirtau", "Темиртау", "09", 50.0549, 72.9646, 12),
    LocationReference("balkhash", "Балхаш", "09", 46.8481, 74.9950, 11),
    LocationReference("saran", "Сарань", "09", 49.7908, 72.8374, 11),
    LocationReference("shakhtinsk", "Шахтинск", "09", 49.7089, 72.5872, 11),
    LocationReference("abay-karaganda", "Абай", "09", 49.6333, 72.8667, 11, ("Абай Карагандинская область",)),
    LocationReference("priozersk", "Приозерск", "09", 46.0311, 73.7025, 11),
    LocationReference("karkaralinsk", "Каркаралинск", "09", 49.4058, 75.4742, 11, ("Қарқаралы",)),
    LocationReference("kostanay", "Костанай", "10", 53.2144, 63.6246, 11),
    LocationReference("rudny", "Рудный", "10", 52.9729, 63.1168, 11),
    LocationReference("lisakovsk", "Лисаковск", "10", 52.5471, 62.4936, 11),
    LocationReference("arkalyk", "Аркалык", "10", 50.2486, 66.9277, 11),
    LocationReference("tobyl", "Тобыл", "10", 53.2065, 63.6978, 11),
    LocationReference("kyzylorda", "Кызылорда", "11", 44.8488, 65.4823, 11, ("Қызылорда",)),
    LocationReference("baikonur", "Байконур", "11", 45.6167, 63.3167, 11),
    LocationReference("aralsk", "Аральск", "11", 46.8000, 61.6667, 11),
    LocationReference("kazaly", "Казалы", "11", 45.7667, 62.1000, 11),
    LocationReference("aktau", "Актау", "12", 43.6532, 51.1975, 11),
    LocationReference("zhanaozen", "Жанаозен", "12", 43.3412, 52.8619, 11, ("Жаңаөзен", "Новый Узень")),
    LocationReference("fort-shevchenko", "Форт-Шевченко", "12", 44.5065, 50.2630, 11),
    LocationReference("turkestan", "Туркестан", "13", 43.2973, 68.2518, 11),
    LocationReference("kentau", "Кентау", "13", 43.5167, 68.5000, 11),
    LocationReference("arys", "Арыс", "13", 42.4300, 68.8083, 11),
    LocationReference("saryagash", "Сарыагаш", "13", 41.4667, 69.1667, 11),
    LocationReference("lenger", "Ленгер", "13", 42.1833, 69.8833, 11),
    LocationReference("zhetisay", "Жетысай", "13", 40.7750, 68.3272, 11),
    LocationReference("shardara", "Шардара", "13", 41.2583, 67.9692, 11),
    LocationReference("pavlodar", "Павлодар", "14", 52.2873, 76.9674, 11),
    LocationReference("ekibastuz", "Экибастуз", "14", 51.7298, 75.3266, 11),
    LocationReference("aksu-pavlodar", "Аксу", "14", 52.0402, 76.9275, 11, ("Аксу Павлодарская область",)),
    LocationReference("petropavl", "Петропавловск", "15", 54.8732, 69.1505, 11, ("Петропавл",)),
    LocationReference("bulaevo", "Булаево", "15", 54.9056, 70.4419, 11),
    LocationReference("mamlyutka", "Мамлютка", "15", 54.9386, 68.5394, 11),
    LocationReference("sergeevka", "Сергеевка", "15", 53.8833, 67.4167, 11),
    LocationReference("taiynsha", "Тайынша", "15", 53.8478, 69.7672, 11),
    LocationReference("oskemen", "Усть-Каменогорск", "16", 49.9484, 82.6275, 11, ("Оскемен",)),
    LocationReference("ridder", "Риддер", "16", 50.3441, 83.5129, 11),
    LocationReference("altai", "Алтай", "16", 49.7265, 84.2718, 11, ("Зыряновск",)),
    LocationReference("serebryansk", "Серебрянск", "16", 49.6819, 83.2892, 11),
    LocationReference("shymkent", "Шымкент", "17", 42.3417, 69.5901, 11, ("Шымкент қаласы",)),
    LocationReference("semey", "Семей", "18", 50.4111, 80.2275, 11),
    LocationReference("kurchatov", "Курчатов", "18", 50.7562, 78.5419, 11),
    LocationReference("taldykorgan", "Талдыкорган", "19", 45.0156, 78.3739, 11, ("Талдықорған",)),
    LocationReference("tekeli", "Текели", "19", 44.8333, 78.8333, 11),
    LocationReference("sarkand", "Сарканд", "19", 45.4111, 79.9186, 11),
    LocationReference("ushtobe", "Уштобе", "19", 45.2536, 77.9828, 11),
    LocationReference("zhezkazgan", "Жезказган", "20", 47.8043, 67.7144, 11, ("Жезқазған",)),
    LocationReference("satpayev", "Сатпаев", "20", 47.8983, 67.5344, 11, ("Сәтбаев",)),
    LocationReference("karazhal", "Каражал", "20", 48.0063, 70.7900, 11),
)

LOCATION_REFERENCES_BY_ID = {item.id: item for item in LOCATION_REFERENCES}

LEGACY_REGION_ALIASES = {
    "2": "01",
    "1025": "01",
    "7": "06",
}


def normalize_region_text(value: str | None) -> str:
    return " ".join(str(value or "").strip().split()).casefold()


def region_reference_for_id(region_id: str | int | None) -> RegionReference | None:
    value = str(region_id or "").strip()
    if value and value.isdigit() and len(value) == 1:
        value = value.zfill(2)
    return REGION_REFERENCES_BY_ID.get(LEGACY_REGION_ALIASES.get(value, value))


def region_reference_for_name(region_name: str | None) -> RegionReference | None:
    normalized = normalize_region_text(region_name)
    if not normalized:
        return None

    for item in REGION_REFERENCES:
        names = (item.name, *item.aliases)
        if any(normalized == normalize_region_text(name) for name in names):
            return item

    for item in LOCATION_REFERENCES:
        names = (item.name, *item.aliases)
        if any(normalized == normalize_region_text(name) for name in names):
            return region_reference_for_id(item.region_id)

    for item in REGION_REFERENCES:
        names = (item.name, *item.aliases)
        if any(normalized in normalize_region_text(name) for name in names):
            return item

    for item in LOCATION_REFERENCES:
        names = (item.name, *item.aliases)
        if any(normalized in normalize_region_text(name) for name in names):
            return region_reference_for_id(item.region_id)
    return None


def canonical_region_reference(
    region_id: str | int | None,
    region_name: str | None = None,
    *,
    prefer_name_on_conflict: bool = False,
) -> RegionReference | None:
    by_id = region_reference_for_id(region_id)
    by_name = region_reference_for_name(region_name)

    if by_id and by_name and by_id.id != by_name.id:
        return by_name if prefer_name_on_conflict else by_id

    return by_id or by_name


def region_payload(item: RegionReference) -> dict[str, Any]:
    return {
        "id": item.id,
        "label": item.name,
        "value": item.id,
        "regionId": item.id,
        "regionName": item.name,
        "center": [item.center_latitude, item.center_longitude],
        "zoom": item.zoom,
        "aliases": list(item.aliases),
        "kind": item.kind,
    }


def location_payload(item: LocationReference) -> dict[str, Any]:
    region = REGION_REFERENCES_BY_ID[item.region_id]
    return {
        "id": f"city:{item.id}",
        "label": item.name,
        "value": item.region_id,
        "regionId": item.region_id,
        "regionName": region.name,
        "center": [item.latitude, item.longitude],
        "zoom": item.zoom,
        "aliases": list(item.aliases),
        "kind": item.kind,
    }


def reference_payloads() -> list[dict[str, Any]]:
    return [region_payload(region) for region in REGION_REFERENCES] + [
        location_payload(location) for location in LOCATION_REFERENCES
    ]


def _sync_region_row(db: Session, item: RegionReference) -> Region:
    region = db.get(Region, item.id)
    if not region:
        region = Region(
            id=item.id,
            name=item.name,
            center_latitude=item.center_latitude,
            center_longitude=item.center_longitude,
            zoom=item.zoom,
        )
        db.add(region)
        return region

    region.name = item.name
    region.center_latitude = item.center_latitude
    region.center_longitude = item.center_longitude
    region.zoom = item.zoom
    return region


def _rewrite_region_fields(row: Any, item: RegionReference) -> None:
    row.region_id = item.id
    if hasattr(row, "region_name"):
        row.region_name = item.name


def _rewrite_address_region(address: dict | None, item: RegionReference) -> dict | None:
    if not address:
        return address

    next_address = dict(address)
    next_address["regionId"] = item.id
    next_address["regionName"] = item.name
    if not next_address.get("latitude"):
        next_address["latitude"] = item.center_latitude
    if not next_address.get("longitude"):
        next_address["longitude"] = item.center_longitude
    return next_address


def _fix_legacy_user_region(user: User) -> None:
    if user.id == "inspector-002" and str(user.region_id or "") == "11":
        user.region_id = "09"
    if user.id == "inspector-003" and str(user.region_id or "") in {"7", "07"}:
        user.region_id = "06"


def sync_region_reference(db: Session) -> None:
    for item in REGION_REFERENCES:
        _sync_region_row(db, item)

    for user in db.query(User).all():
        _fix_legacy_user_region(user)
        item = canonical_region_reference(user.region_id, None)
        if item:
            user.region_id = item.id

    for model in (SupervisorObject, Prescription, Inspection):
        for row in db.query(model).all():
            item = canonical_region_reference(
                getattr(row, "region_id", None),
                getattr(row, "region_name", None),
                prefer_name_on_conflict=True,
            )
            if item:
                _rewrite_region_fields(row, item)

    for obj in db.query(SupervisorObject).all():
        item = canonical_region_reference(obj.region_id, obj.region_name, prefer_name_on_conflict=True)
        if not item:
            continue
        is_fallback = abs(float(obj.latitude) - 48.2) < 0.000001 and abs(float(obj.longitude) - 67.3) < 0.000001
        if is_fallback:
            obj.latitude = item.center_latitude
            obj.longitude = item.center_longitude

    for org in db.query(CustomerOrganization).all():
        legal_item = canonical_region_reference(
            (org.legal_address or {}).get("regionId"),
            (org.legal_address or {}).get("regionName"),
            prefer_name_on_conflict=True,
        )
        if legal_item:
            org.legal_address = _rewrite_address_region(org.legal_address, legal_item)

        actual_item = canonical_region_reference(
            (org.actual_address or {}).get("regionId") if org.actual_address else None,
            (org.actual_address or {}).get("regionName") if org.actual_address else None,
            prefer_name_on_conflict=True,
        )
        if actual_item:
            org.actual_address = _rewrite_address_region(org.actual_address, actual_item)

    for legacy_id in {"2", "7", "21"}:
        legacy = db.get(Region, legacy_id)
        if legacy:
            db.delete(legacy)
