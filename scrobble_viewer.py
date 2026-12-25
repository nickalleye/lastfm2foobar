"""Standalone viewer for scrobbles.db (read-only diagnostic tool).

Run:
    python3 scrobble_viewer.py [path/to/scrobbles.db]

Shows scrobbles with filtering (artist / album / title / source / date
range) and sorting, plus a per-track aggregated view (play counts merged
with player_stats) and a players tab. The database is opened read-only.
"""
import os
import sqlite3
import sys
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

try:
    from logic.gui_common import application_directory
    from logic.scrobble_db import SCROBBLE_DB
except ImportError:
    SCROBBLE_DB = "scrobbles.db"
    application_directory = None


SORT_COLUMNS_RAW = {
    "time": "uts",
    "artist": "artist",
    "album": "album",
    "title": "title",
    "source": "source",
}

SORT_COLUMNS_AGG = {
    "artist": "artist",
    "album": "album",
    "title": "title",
    "count": "count",
    "first": "first_uts",
    "last": "last_uts",
    "scrobbles": "scrobble_count",
    "player": "player_count",
}


def format_time(unix_ts):
    if unix_ts is None:
        return ""
    try:
        return datetime.fromtimestamp(int(unix_ts)).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return str(unix_ts)


def parse_local_to_unix(text):
    text = (text or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return int(datetime.strptime(text, fmt).timestamp())
        except ValueError:
            continue
    raise ValueError(f"Cannot parse date: {text!r} "
                     "(expected YYYY-MM-DD or YYYY-MM-DD HH:MM[:SS])")


class ScrobbleViewer(tk.Toplevel):
    def __init__(self, db_path=None, master=None):
        super().__init__(master)
        self.title("scrobbles.db viewer")
        self.geometry("1200x750")
        self.minsize(900, 500)
        self.db_path = None
        self.conn = None
        self.raw_sort = ("time", True)          # (sort key, descending)
        self.agg_sort = ("count", True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_ui()
        if db_path:
            self.open_db(db_path)

    def _on_close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None
        self.destroy()

    # ---------- UI ----------
    def _build_ui(self):
        top = tk.Frame(self, padx=8, pady=6)
        top.pack(fill="x")

        tk.Label(top, text="Database:").pack(side="left")
        self.path_var = tk.StringVar()
        tk.Entry(top, textvariable=self.path_var).pack(
            side="left", fill="x", expand=True, padx=4
        )
        tk.Button(top, text="Open...", command=self.browse).pack(side="left")
        tk.Button(top, text="Load", command=self.load_path).pack(side="left", padx=(4, 0))

        filters = tk.LabelFrame(self, text="Filters", padx=6, pady=6)
        filters.pack(fill="x", padx=8, pady=(0, 6))

        self.artist_var = tk.StringVar()
        self.album_var = tk.StringVar()
        self.title_var = tk.StringVar()
        self.source_var = tk.StringVar(value="all")
        self.from_var = tk.StringVar()
        self.to_var = tk.StringVar()

        def add(label, var, column, width=22):
            tk.Label(filters, text=label).grid(row=0, column=column, sticky="e", padx=(6, 2))
            entry = tk.Entry(filters, textvariable=var, width=width)
            entry.grid(row=0, column=column + 1, sticky="w")
            entry.bind("<Return>", lambda _e: self.refresh())
            return entry

        add("Artist contains:", self.artist_var, 0)
        add("Album contains:", self.album_var, 2)
        add("Title contains:", self.title_var, 4)
        add("Source:", self.source_var, 6, width=10)
        self.source_var.set("all")
        source_box = filters.grid_slaves(row=0, column=7)[0]
        source_box.destroy()
        combo = ttk.Combobox(
            filters, textvariable=self.source_var, width=10,
            values=("all", "lastfm", "manual"), state="readonly"
        )
        combo.grid(row=0, column=7, sticky="w")

        row2 = tk.Frame(filters)
        row2.grid(row=1, column=0, columnspan=9, sticky="w", pady=(6, 0))
        tk.Label(row2, text="From:").pack(side="left")
        tk.Entry(row2, textvariable=self.from_var, width=18).pack(side="left", padx=(2, 10))
        tk.Label(row2, text="To:").pack(side="left")
        tk.Entry(row2, textvariable=self.to_var, width=18).pack(side="left", padx=(2, 10))
        tk.Label(row2, text="(YYYY-MM-DD [HH:MM])").pack(side="left", padx=(0, 10))
        tk.Button(row2, text="Apply", command=self.refresh).pack(side="left")
        tk.Button(row2, text="Reset", command=self.reset_filters).pack(side="left", padx=(4, 0))

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(0, 6))

        self.raw_tab = tk.Frame(self.notebook)
        self.agg_tab = tk.Frame(self.notebook)
        self.players_tab = tk.Frame(self.notebook)
        self.stats_tab = tk.Frame(self.notebook)
        self.notebook.add(self.raw_tab, text="Recent scrobbles")
        self.notebook.add(self.agg_tab, text="Total scrobbles")
        self.notebook.add(self.players_tab, text="player_stats")
        self.notebook.add(self.stats_tab, text="Summary")

        self.raw_tree = self._make_tree(
            self.raw_tab,
            columns=("time", "artist", "album", "title", "source", "id"),
            headings=("Time", "Artist", "Album", "Title", "Source", "ID"),
            widths=(150, 220, 220, 300, 80, 70),
            sort_callback=lambda col: self._sort_raw(col),
        )
        self.raw_tree.heading("time", text="Time ▼")
        self.agg_tree = self._make_tree(
            self.agg_tab,
            columns=("artist", "title", "album", "count", "first", "last"),
            headings=("Artist", "Title", "Album", "Plays", "First", "Last"),
            widths=(200, 260, 200, 90, 140, 140),
            sort_callback=lambda col: self._sort_agg(col),
        )
        self.agg_tree.heading("count", text="Plays ▼")
        self.mismatch_var = tk.BooleanVar(value=False)
        self.mismatch_button = tk.Button(
            self.agg_tab,
            text="Show mismatches only",
            command=self.toggle_agg_mismatches,
        )
        self.mismatch_button.pack(side="top", anchor="w", padx=4, pady=(0, 4), before=self.agg_tree.master)
        self.players_tree = self._make_tree(
            self.players_tab,
            columns=("artist", "album", "title", "playcount", "lastplayed", "updated_at"),
            headings=("Artist", "Album", "Title", "Playcount", "Last played", "Updated"),
            widths=(220, 220, 300, 100, 150, 170),
        )
        self.stats_text = tk.Text(self.stats_tab, wrap="word", undo=True)
        self.stats_text.pack(fill="both", expand=True)

        self._context_menu = tk.Menu(self, tearoff=0)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        self.status = tk.Label(self, anchor="w", padx=8)
        self.status.pack(fill="x", side="bottom")

    def _make_tree(self, parent, columns, headings, widths, sort_callback=None):
        frame = tk.Frame(parent)
        frame.pack(side="top", fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=columns, show="headings")
        for col, heading, width in zip(columns, headings, widths):
            if sort_callback is not None:
                tree.heading(
                    col, text=heading,
                    command=lambda c=col: sort_callback(c)
                )
            else:
                tree.heading(col, text=heading)
            tree.column(col, width=width, anchor="w")
        scroll_y = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        scroll_x = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        tree.pack(side="left", fill="both", expand=True)
        tree.bind("<Button-3>", lambda e, t=tree: self._tree_context_menu(e, t))
        return tree

    def _tree_context_menu(self, event, tree):
        row = tree.identify_row(event.y)
        if not row:
            return
        tree.selection_set(row)
        tree.focus(row)
        menu = self._context_menu
        menu.delete(0, tk.END)
        menu.add_command(
            label="Copy row",
            command=lambda: self._copy_tree_row(tree, row)
        )
        selected = tree.selection()
        if len(selected) > 1:
            menu.add_command(
                label=f"Copy selected rows ({len(selected)})",
                command=lambda: self._copy_tree_rows(tree, selected)
            )
        menu.tk_popup(event.x_root, event.y_root)
        menu.grab_release()

    def _copy_tree_row(self, tree, row):
        self._copy_tree_rows(tree, (row,))

    def _copy_tree_rows(self, tree, rows):
        lines = []
        for row in rows:
            values = tree.item(row, "values")
            lines.append("\t".join(str(v) for v in values))
        text = "\n".join(lines)
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update_idletasks()
        self.status.config(text=f"Copied {len(lines)} row(s)")

    # ---------- DB ----------
    def browse(self):
        path = filedialog.askopenfilename(
            title="Select scrobbles.db",
            filetypes=[("SQLite database", "*.db"), ("All files", "*.*")]
        )
        if path:
            self.path_var.set(path)
            self.open_db(path)

    def load_path(self):
        path = self.path_var.get().strip()
        if path:
            self.open_db(path)

    def open_db(self, path):
        if not os.path.isfile(path):
            messagebox.showerror("Error", f"File not found: {path}")
            return
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            conn.execute("SELECT 1").fetchone()
        except sqlite3.Error as e:
            messagebox.showerror("Error", f"Could not open database:\n{e}")
            return
        if self.conn is not None:
            self.conn.close()
        self.conn = conn
        self.db_path = path
        self.path_var.set(path)
        self.refresh()

    def reset_filters(self):
        for var in (self.artist_var, self.album_var, self.title_var,
                    self.from_var, self.to_var):
            var.set("")
        self.source_var.set("all")
        self.refresh()

    def _date_bounds(self):
        """Return ``(start, end, error)`` for the date filter.

        On a parse error ``error`` is a message and ``start``/``end`` are
        ``None``; callers should show ``error`` and skip the refresh.
        """
        try:
            start = parse_local_to_unix(self.from_var.get())
            end = parse_local_to_unix(self.to_var.get())
        except ValueError as e:
            return None, None, str(e)
        if end is not None and ":" not in self.to_var.get():
            end += 86399  # through the end of the day
        return start, end, None

    def _where_clause(self, start, end, alias=""):
        p = (alias + ".") if alias else ""
        clauses = []
        params = []
        artist = self.artist_var.get().strip()
        album = self.album_var.get().strip()
        title = self.title_var.get().strip()
        source = self.source_var.get().strip()
        if artist:
            clauses.append(f"{p}artist LIKE ?")
            params.append(f"%{artist}%")
        if album:
            clauses.append(f"{p}album LIKE ?")
            params.append(f"%{album}%")
        if title:
            clauses.append(f"{p}title LIKE ?")
            params.append(f"%{title}%")
        if source and source != "all":
            clauses.append(f"{p}source = ?")
            params.append(source)
        if start is not None:
            clauses.append(f"{p}uts >= ?")
            params.append(start)
        if end is not None:
            clauses.append(f"{p}uts <= ?")
            params.append(end)
        return ("WHERE " + " AND ".join(clauses)) if clauses else "", params

    def refresh(self):
        if self.conn is None:
            return
        start, end, error = self._date_bounds()
        if error is not None:
            self.status.config(text=f"Date error: {error}")
            return
        tab_index = self.notebook.index(self.notebook.select())
        if tab_index == 0:
            self.refresh_raw(start, end)
        elif tab_index == 1:
            self.refresh_agg(start, end)
        elif tab_index == 2:
            self.refresh_players()
        else:
            self.refresh_stats()

    def _on_tab_changed(self, _event=None):
        self.refresh()

    def _sort_raw(self, col):
        key = col if col != "id" else "time"
        if self.raw_sort[0] == key:
            self.raw_sort = (key, not self.raw_sort[1])
        else:
            self.raw_sort = (key, True)
        self.refresh()

    def toggle_agg_mismatches(self):
        self.mismatch_var.set(not self.mismatch_var.get())
        self.mismatch_button.config(
            text=("Showing mismatches only" if self.mismatch_var.get()
                  else "Show mismatches only")
        )
        start, end, error = self._date_bounds()
        if error is not None:
            self.status.config(text=f"Date error: {error}")
            return
        self.refresh_agg(start, end)

    def _sort_agg(self, col):
        if self.agg_sort[0] == col:
            self.agg_sort = (col, not self.agg_sort[1])
        else:
            self.agg_sort = (col, True)
        start, end, error = self._date_bounds()
        if error is not None:
            self.status.config(text=f"Date error: {error}")
            return
        self.refresh_agg(start, end)

    def refresh_raw(self, start, end):
        conn = self.conn
        if conn is None:
            return
        for row in self.raw_tree.get_children():
            self.raw_tree.delete(row)
        key, desc = self.raw_sort
        sql_col = SORT_COLUMNS_RAW.get(key, "uts")
        where, params = self._where_clause(start, end)
        sql = (
            "SELECT uts, artist, album, title, source, id FROM scrobbles "
            f"{where} ORDER BY {sql_col} {'DESC' if desc else 'ASC'}, id "
            "LIMIT 50000"
        )
        rows = conn.execute(sql, params).fetchall()
        for uts, artist, album, title, source, row_id in rows:
            self.raw_tree.insert("", "end", values=(
                format_time(uts), artist or "", album or "", title or "",
                source or "", row_id
            ))
        self.status.config(
            text=f"Scrobbles shown: {len(rows):,} (limit 50,000) | {self.db_path}"
        )

    def _player_where_clause(self, start, end):
        """Filter player_stats by artist/album/title and lastplayed dates."""
        clauses = []
        params = []
        artist = self.artist_var.get().strip()
        album = self.album_var.get().strip()
        title = self.title_var.get().strip()
        if artist:
            clauses.append("artist LIKE ?")
            params.append(f"%{artist}%")
        if album:
            clauses.append("album LIKE ?")
            params.append(f"%{album}%")
        if title:
            clauses.append("title LIKE ?")
            params.append(f"%{title}%")
        if start is not None:
            clauses.append("lastplayed >= ?")
            params.append(start)
        if end is not None:
            clauses.append("lastplayed <= ?")
            params.append(end)
        return ("WHERE " + " AND ".join(clauses)) if clauses else "", params

    def refresh_agg(self, start=None, end=None):
        conn = self.conn
        if conn is None:
            return
        for row in self.agg_tree.get_children():
            self.agg_tree.delete(row)
        key, desc = self.agg_sort
        where, params = self._where_clause(start, end)
        order_col = SORT_COLUMNS_AGG.get(key, "count")
        sql = f"""
            SELECT artist_key, title_key,
                   MIN(artist), MIN(NULLIF(album, '')), MIN(title),
                   COUNT(*), MIN(uts), MAX(uts)
            FROM scrobbles
            {where}
            GROUP BY artist_key, title_key
        """
        scrobbles = {}
        for artist_key, title_key, artist, album, title, count, first, last in conn.execute(
            sql, params
        ):
            scrobbles[(artist_key, title_key)] = {
                "artist": artist, "album": album, "title": title,
                "count": count, "first": first, "last": last,
            }
        player = {}
        source = self.source_var.get().strip()
        if source and source != "all":
            # Source filter only applies to scrobbles; player-only tracks
            # cannot match it, so skip them entirely.
            player_sql = (
                "SELECT artist_key, title_key, artist, album, title, playcount, "
                "lastplayed FROM player_stats WHERE 0"
            )
            player_params = []
        else:
            p_where, player_params = self._player_where_clause(start, end)
            player_sql = (
                "SELECT artist_key, title_key, artist, album, title, playcount, lastplayed "
                f"FROM player_stats {p_where}"
            )
        for artist_key, title_key, artist, album, title, playcount, lastplayed in conn.execute(
            player_sql, player_params
        ):
            player[(artist_key, title_key)] = {
                "artist": artist, "album": album, "title": title,
                "playcount": playcount or 0, "lastplayed": lastplayed,
            }

        keys = set(scrobbles) | set(player)
        merged = []
        for k in keys:
            s = scrobbles.get(k)
            p = player.get(k)
            base = s if s is not None else p
            assert base is not None
            artist = base["artist"]
            title = base["title"]
            album = base.get("album") or ""
            if s is not None and not album:
                album = s.get("album") or ""
            s_count = s["count"] if s else 0
            p_count = p["playcount"] if p else 0
            total = max(s_count, p_count)
            first = s["first"] if s else None
            last = s["last"] if s else None
            if p and p["lastplayed"] is not None:
                last = p["lastplayed"] if last is None else max(last, p["lastplayed"])
                if first is None:
                    first = p["lastplayed"]
            merged.append({
                "artist": artist or "", "album": album,
                "title": title or "",
                "count": total, "first_uts": first, "last_uts": last,
                "scrobble_count": s_count, "player_count": p_count,
            })

        def sort_value(item):
            value = item.get(order_col)
            if value is None:
                return (1, 0) if desc else (-1, 0)
            if order_col == "count":
                return (0, value)
            if order_col in ("first_uts", "last_uts"):
                return (0, value)
            return (0, str(value).lower())

        merged.sort(key=sort_value, reverse=desc)
        if self.mismatch_var.get():
            merged = [m for m in merged if m["scrobble_count"] != m["player_count"]]
        for item in merged:
            self.agg_tree.insert("", "end", values=(
                item["artist"], item["title"], item["album"], item["count"],
                format_time(item["first_uts"]), format_time(item["last_uts"]),
            ))

    def refresh_players(self):
        conn = self.conn
        if conn is None:
            return
        for row in self.players_tree.get_children():
            self.players_tree.delete(row)
        for artist, album, title, playcount, lastplayed, updated_at in conn.execute(
            """
            SELECT artist, album, title, playcount, lastplayed, updated_at
            FROM player_stats ORDER BY lastplayed DESC LIMIT 50000
            """
        ):
            self.players_tree.insert("", "end", values=(
                artist or "", album or "", title or "", playcount or 0,
                format_time(lastplayed), updated_at or ""
            ))

    def refresh_stats(self):
        conn = self.conn
        if conn is None:
            return
        self.stats_text.delete("1.0", tk.END)
        lines = [f"Database: {self.db_path}", ""]
        for table in ("scrobbles", "player_stats"):
            try:
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                lines.append(f"{table}: {count:,} rows")
            except sqlite3.Error as e:
                lines.append(f"{table}: error — {e}")
        try:
            rows = conn.execute(
                "SELECT source, COUNT(*) FROM scrobbles GROUP BY source"
            ).fetchall()
            lines.append("")
            lines.append("By source:")
            for source, count in rows:
                lines.append(f"  {source}: {count:,}")
        except sqlite3.Error as e:
            lines.append(f"Error: {e}")
        try:
            rows = conn.execute(
                "SELECT COUNT(*) FROM ("
                "SELECT 1 FROM scrobbles GROUP BY artist_key, title_key)"
            ).fetchone()[0]
            lines.append("")
            lines.append(f"Unique tracks: {rows:,}")
        except sqlite3.Error:
            pass
        for pragma in ("page_count", "page_size", "freelist_count", "user_version"):
            try:
                value = conn.execute(f"PRAGMA {pragma}").fetchone()[0]
                lines.append(f"{pragma}: {value:,}")
            except sqlite3.Error:
                pass
        self.stats_text.insert(tk.END, "\n".join(lines))


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else None
    if path is None:
        candidates = []
        if application_directory is not None:
            candidates.append(
                os.path.join(application_directory(), "userdata", SCROBBLE_DB)
            )
        candidates.append(os.path.join(os.getcwd(), SCROBBLE_DB))
        for candidate in candidates:
            if os.path.isfile(candidate):
                path = candidate
                break
    root = tk.Tk()
    root.withdraw()
    app = ScrobbleViewer(path, master=root)
    app.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()
