"""Панель PY-B2R над kino.db: фільтри, форма awards, session_state, метрика і графіки."""
import sqlite3
from pathlib import Path
from time import perf_counter
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

VARIANT_CODE = "PY-B2R"
DB = Path(__file__).parent / "kino.db"

st.set_page_config(page_title=f"Кінопанель ({VARIANT_CODE})", layout="wide")


@st.cache_resource
def zyednannya() -> sqlite3.Connection:
    conn = sqlite3.connect(DB, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@st.cache_data
def otrymaty_rezhysseriv() -> list[str]:
    rows = pd.read_sql(
        "SELECT DISTINCT director FROM films WHERE director IS NOT NULL ORDER BY director",
        zyednannya(),
    )
    return rows["director"].tolist()


@st.cache_data
def otrymaty_film_options() -> dict[str, int]:
    df_f = pd.read_sql(
        "SELECT id, title, year FROM films ORDER BY title, year",
        zyednannya(),
    )
    return {f"{r['title']} ({r['year']}) [id={r['id']}]": int(r["id"]) for _, r in df_f.iterrows()}


def chytaty_filmy_bez_keshu(rik_vid: int, rik_do: int, rezhyssery: tuple[str, ...]) -> pd.DataFrame:
    where_clauses = ["f.year BETWEEN ? AND ?"]
    params: list[object] = [rik_vid, rik_do]

    if rezhyssery:
        placeholders = ", ".join("?" for _ in rezhyssery)
        where_clauses.append(f"f.director IN ({placeholders})")
        params.extend(rezhyssery)

    sql = f"""
        SELECT
            f.id,
            f.title,
            f.year,
            f.director,
            f.duration_min,
            COUNT(v.id) AS pereglyadiv,
            COALESCE(SUM(v.viewers), 0) AS glyadachiv,
            CASE WHEN EXISTS (SELECT 1 FROM awards a WHERE a.film_id = f.id) THEN 1 ELSE 0 END AS has_award
        FROM films AS f
        LEFT JOIN views AS v ON v.film_id = f.id
        WHERE {' AND '.join(where_clauses)}
        GROUP BY f.id
        ORDER BY glyadachiv DESC, f.title ASC
    """
    return pd.read_sql(sql, zyednannya(), params=tuple(params))


@st.cache_data
def zavantazhyty_filmy(rik_vid: int, rik_do: int, rezhyssery: tuple[str, ...]) -> pd.DataFrame:
    return chytaty_filmy_bez_keshu(rik_vid, rik_do, rezhyssery)


@st.cache_data
def zavantazhyty_misci(rik_vid: int, rik_do: int, rezhyssery: tuple[str, ...]) -> pd.DataFrame:
    where_clauses = ["f.year BETWEEN ? AND ?"]
    params: list[object] = [rik_vid, rik_do]

    if rezhyssery:
        placeholders = ", ".join("?" for _ in rezhyssery)
        where_clauses.append(f"f.director IN ({placeholders})")
        params.extend(rezhyssery)

    sql = f"""
        SELECT
            substr(v.viewed_on, 1, 7) AS misyats,
            SUM(v.viewers) AS glyadachiv
        FROM views AS v
        JOIN films AS f ON f.id = v.film_id
        WHERE {' AND '.join(where_clauses)}
        GROUP BY misyats
        ORDER BY misyats ASC
    """
    df_m = pd.read_sql(sql, zyednannya(), params=tuple(params))
    if not df_m.empty:
        df_m["nakopycheno_glyadachiv"] = df_m["glyadachiv"].cumsum()
    return df_m


@st.cache_data
def zavantazhyty_seansy(rik_vid: int, rik_do: int, rezhyssery: tuple[str, ...]) -> pd.DataFrame:
    where_clauses = ["f.year BETWEEN ? AND ?"]
    params: list[object] = [rik_vid, rik_do]

    if rezhyssery:
        placeholders = ", ".join("?" for _ in rezhyssery)
        where_clauses.append(f"f.director IN ({placeholders})")
        params.extend(rezhyssery)

    sql = f"""
        SELECT v.viewers
        FROM views AS v
        JOIN films AS f ON f.id = v.film_id
        WHERE {' AND '.join(where_clauses)}
    """
    return pd.read_sql(sql, zyednannya(), params=tuple(params))


@st.cache_data
def zavantazhyty_awards() -> pd.DataFrame:
    return pd.read_sql(
        """
        SELECT a.id, a.film_id, f.title AS film_title, a.festival, a.year, a.won
        FROM awards AS a
        JOIN films AS f ON f.id = a.film_id
        ORDER BY a.id DESC
        """,
        zyednannya(),
    )


if "added_awards_count" not in st.session_state:
    st.session_state["added_awards_count"] = 0
if "last_added_award" not in st.session_state:
    st.session_state["last_added_award"] = None

st.title(f"Кінопанель ({VARIANT_CODE}) — аналітика фільмів, переглядів та нагород")

vs_rezh = otrymaty_rezhysseriv()
film_map = otrymaty_film_options()

with st.sidebar:
    st.header("Фільтри")
    rik_vid, rik_do = st.slider("Діапазон років випуску", 1920, 2020, (1971, 2020))
    obrani_rezh = st.multiselect("Режисери (порожньо = усі)", options=vs_rezh, default=[])
    pokazaty_awards = st.checkbox("Показувати сирі рядки таблиці awards", value=False)

    st.divider()
    st.subheader("Додати нагороду (awards)")
    with st.form("dodaty_award"):
        obrany_film_label = st.selectbox("Фільм", options=list(film_map.keys()))
        festival_val = st.text_input("Фестиваль", placeholder="Наприклад: Кіноколо")
        award_year_val = st.number_input("Рік нагороди", min_value=1920, max_value=2026, value=2024, step=1)
        won_val = st.selectbox("Перемога (won)", options=[0, 1], index=1)
        nadislano = st.form_submit_button("Додати")

    if nadislano:
        if not festival_val.strip():
            st.warning("Вкажіть назву фестивалю.")
        else:
            film_id_val = film_map[obrany_film_label]
            with zyednannya() as conn:
                conn.execute(
                    "INSERT INTO awards (film_id, festival, year, won) VALUES (?, ?, ?, ?)",
                    (film_id_val, festival_val.strip(), int(award_year_val), int(won_val)),
                )
            st.session_state["added_awards_count"] += 1
            st.session_state["last_added_award"] = (
                f"film_id={film_id_val}, фестиваль='{festival_val.strip()}', рік={int(award_year_val)}, won={int(won_val)}"
            )
            st.cache_data.clear()
            st.success("Нагороду додано до бази!")

t0 = perf_counter()
chytaty_filmy_bez_keshu(rik_vid, rik_do, tuple(obrani_rezh))
bez_keshu = (perf_counter() - t0) * 1000

t0 = perf_counter()
df_filmy = zavantazhyty_filmy(rik_vid, rik_do, tuple(obrani_rezh))
z_keshem = (perf_counter() - t0) * 1000

print(f"ЗАМІР {rik_vid}-{rik_do}: без кешу {bez_keshu:.1f} мс, з кешем {z_keshem:.1f} мс", flush=True)

share_with_awards = (
    (df_filmy["has_award"].sum() / len(df_filmy) * 100) if len(df_filmy) > 0 else 0.0
)

m1, m2, m3 = st.columns(3)
m1.metric("Частка фільмів із нагородами", f"{share_with_awards:.1f}%")
m2.metric("Фільмів у вибірці", len(df_filmy))
m3.metric("Додано нагород у сесії", st.session_state["added_awards_count"])

if st.session_state["last_added_award"]:
    st.caption(f"Останній доданий запис у сесії: {st.session_state['last_added_award']}")

tab_dani, tab_grafiky = st.tabs(["Дані", "Графіки"])

with tab_dani:
    if df_filmy.empty:
        st.info("За обраними фільтрами немає жодного фільму.")
    else:
        st.dataframe(df_filmy, width="stretch")

    if pokazaty_awards:
        st.subheader("Сирі рядки таблиці awards")
        st.dataframe(zavantazhyty_awards(), width="stretch")

with tab_grafiky:
    if df_filmy.empty:
        st.info("Немає даних для побудови графіків за поточними фільтрами.")
    else:
        st.subheader("Накопичені глядачі за місяцями")
        df_m = zavantazhyty_misci(rik_vid, rik_do, tuple(obrani_rezh))
        if df_m.empty:
            st.info("Немає переглядів за обраними фільтрами.")
        else:
            st.area_chart(df_m.set_index("misyats")[["nakopycheno_glyadachiv"]])

        st.subheader("Гістограма кількості глядачів на один перегляд")
        df_s = zavantazhyty_seansy(rik_vid, rik_do, tuple(obrani_rezh))
        if df_s.empty:
            st.info("Немає даних про сеанси для гістограми.")
        else:
            fig, ax = plt.subplots()
            ax.hist(df_s["viewers"], bins=20)
            ax.set_xlabel("Глядачів за перегляд")
            ax.set_ylabel("Кількість переглядів")
            st.pyplot(fig)
            plt.close(fig)
