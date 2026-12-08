import sys
import os
import tkinter as tk
from queue import Empty, Queue
from threading import Thread

from converter import convert as run_conversion


def convert():
    output_box.delete("1.0", tk.END)
    output_box.insert(tk.END, "Starting conversion...\n\n")
    convert_button.config(state=tk.DISABLED)

    if getattr(sys, "frozen", False):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))

    messages = Queue()

    def report(message):
        messages.put(("log", message))

    def run():
        try:
            run_conversion(base_path, progress_callback=report)
        except Exception as e:
            messages.put(("error", str(e)))
        finally:
            messages.put(("finished", None))

    worker = Thread(target=run)
    worker.start()
    failed = False

    def update_output():
        nonlocal failed

        try:
            while True:
                message_type, message = messages.get_nowait()

                if message_type == "log":
                    follow_output = output_box.yview()[1] >= 0.999
                    output_box.insert(tk.END, message + "\n")
                    if follow_output:
                        output_box.see(tk.END)
                elif message_type == "error":
                    failed = True
                    output_box.insert(tk.END, f"\n❌ Conversion failed:\n{message}")
                elif message_type == "finished":
                    if not failed:
                        output_box.insert(
                            tk.END,
                            "\n✅ Conversion completed successfully."
                        )
                    convert_button.config(state=tk.NORMAL)
                    output_box.see(tk.END)
                    return
        except Empty:
            pass

        root.after(100, update_output)

    root.after(100, update_output)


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

output_frame = tk.Frame(frame)
output_frame.pack(fill="both", expand=True)

output_scrollbar = tk.Scrollbar(
    output_frame,
    orient="vertical"
)

output_box = tk.Text(
    output_frame,
    width=100,
    height=18,
    yscrollcommand=output_scrollbar.set
)

output_scrollbar.config(command=output_box.yview)
output_scrollbar.pack(side="right", fill="y")
output_box.pack(side="left", fill="both", expand=True)

output_box.insert(
    tk.END,
    "Ready.\n"
)

root.mainloop()