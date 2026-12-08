import sys
import os
import tkinter as tk
from contextlib import redirect_stdout
from io import StringIO

from converter import convert as run_conversion


def convert():
    output_box.delete("1.0", tk.END)
    output_box.insert(
        tk.END,
        "Starting conversion...\n\n"
    )
    root.update()

    try:
        if getattr(sys, "frozen", False):
            base_path = os.path.dirname(sys.executable)
        else:
            base_path = os.path.dirname(os.path.abspath(__file__))

        captured_output = StringIO()
        with redirect_stdout(captured_output):
            run_conversion(base_path)

        output_box.insert(tk.END, captured_output.getvalue())
        output_box.insert(
            tk.END,
            "\n\n✅ Conversion completed successfully."
        )
    except Exception as e:
        output_box.insert(
            tk.END,
            f"\n\n❌ Conversion failed:\n{e}"
        )


root = tk.Tk()

root.title("Last.fm → foobar2000")
root.geometry("800x500")
root.resizable(False, False)

frame = tk.Frame(root, padx=10, pady=10)
frame.pack(fill="both", expand=True)

title_label = tk.Label(
    frame,
    text="Last.fm → foobar2000 Playback Statistics Import",
    font=("Segoe UI", 12, "bold")
)

title_label.pack(pady=(0, 15))

instructions = tk.Label(
    frame,
    justify="left",
    text=(
        "Place the following files next to the application:\n\n"
        "• lastfm.json\n"
        "• library.txt\n"
        "• playback_statistics.xml\n\n"
        "Then click Convert."
    )
)

instructions.pack(anchor="w")

convert_button = tk.Button(
    frame,
    text="Convert",
    command=convert,
    height=2,
    width=20
)

convert_button.pack(pady=15)

output_box = tk.Text(
    frame,
    width=100,
    height=18
)

output_box.pack(fill="both", expand=True)

output_box.insert(
    tk.END,
    "Ready.\n"
)

root.mainloop()