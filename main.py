import tkinter as tk
import math
import random


class DiningRestaurant:
    """Animated Dining Philosophers demonstration using Tkinter."""

    def __init__(self, root):
        self.root = root
        self.root.title("Dining Philosophers - Animated Restaurant")
        self.root.geometry("1000x780")
        self.root.minsize(900, 700)
        self.root.configure(bg="#f5e6cf")

        self.cx = 475
        self.cy = 245
        self.running = False
        self.mode = "Normal"
        self.tick = 0

        # Philosopher states and fork ownership.
        # Fork k lies between philosopher k and philosopher (k + 1) % 5.
        # Therefore philosopher i needs forks i and (i - 1) % 5.
        self.states = ["Thinking"] * 5
        self.forks = [None] * 5
        self.timers = [0] * 5
        self.meals = [0] * 5
        self.admitted = set()

        # Animation information for each moving fork.
        self.fork_anim = {}
        self.animation_id = None
        self.simulation_id = None

        self.people = []
        self.fork_positions = []

        for i in range(5):
            angle = math.radians(-90 + i * 72)
            self.people.append((
                self.cx + 180 * math.cos(angle),
                self.cy + 180 * math.sin(angle)
            ))

        for i in range(5):
            angle = math.radians(-54 + i * 72)
            self.fork_positions.append((
                self.cx + 135 * math.cos(angle),
                self.cy + 135 * math.sin(angle)
            ))

        tk.Label(
            root,
            text="DINING PHILOSOPHERS RESTAURANT",
            font=("Arial", 22, "bold"),
            bg="#f5e6cf",
            fg="#633d25"
        ).pack(pady=(10, 2))

        tk.Label(
            root,
            text="Operating System  |  Process Synchronization",
            font=("Arial", 11),
            bg="#f5e6cf",
            fg="#795548"
        ).pack(pady=(0, 4))

        self.canvas = tk.Canvas(
            root,
            width=950,
            height=510,
            bg="#f5e6cf",
            highlightthickness=0
        )
        self.canvas.pack(padx=10, pady=0)

        self.status = tk.Label(
            root,
            text="Choose a mode, then press START.",
            font=("Arial", 10, "bold"),
            bg="#f5e6cf",
            fg="#633d25",
            wraplength=950
        )
        self.status.pack(pady=3)

        self.stats = tk.Label(
            root,
            text="Total meals served: 0",
            font=("Arial", 11, "bold"),
            bg="#f5e6cf",
            fg="#8b4513"
        )
        self.stats.pack(pady=2)

        mode_frame = tk.Frame(root, bg="#f5e6cf")
        mode_frame.pack(pady=5)

        tk.Button(
            mode_frame, text="NORMAL MODE",
            command=lambda: self.select_mode("Normal"),
            bg="#2e8b57", fg="white", width=16,
            font=("Arial", 10, "bold")
        ).pack(side="left", padx=5)

        tk.Button(
            mode_frame, text="DEADLOCK DEMO",
            command=lambda: self.select_mode("Deadlock"),
            bg="#b94040", fg="white", width=16,
            font=("Arial", 10, "bold")
        ).pack(side="left", padx=5)

        tk.Button(
            mode_frame, text="SEMAPHORE MODE",
            command=lambda: self.select_mode("Semaphore"),
            bg="#3478a8", fg="white", width=16,
            font=("Arial", 10, "bold")
        ).pack(side="left", padx=5)

        control_frame = tk.Frame(root, bg="#f5e6cf")
        control_frame.pack(pady=5)

        tk.Button(
            control_frame, text="START", command=self.start,
            bg="#2e8b57", fg="white", width=12,
            font=("Arial", 10, "bold")
        ).pack(side="left", padx=7)

        tk.Button(
            control_frame, text="PAUSE", command=self.pause,
            bg="#e0a52b", fg="white", width=12,
            font=("Arial", 10, "bold")
        ).pack(side="left", padx=7)

        tk.Button(
            control_frame, text="RESET", command=self.reset,
            bg="#795548", fg="white", width=12,
            font=("Arial", 10, "bold")
        ).pack(side="left", padx=7)

        self.draw_scene()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    # Return the hand position for one of the philosopher's two forks.
    def hand_position(self, philosopher, fork_number):
        x, y = self.people[philosopher]
        dx = self.cx - x
        dy = self.cy - y
        length = math.hypot(dx, dy)
        ux, uy = dx / length, dy / length
        side_x, side_y = -uy, ux

        offset = -12 if fork_number == philosopher else 12
        return (
            x + ux * 67 + side_x * offset,
            y + uy * 67 + side_y * offset
        )

    def move_fork(self, fork_number, destination, returning=False):
        # Continue from the current animated position if one exists.
        if fork_number in self.fork_anim:
            start = self.fork_anim[fork_number].get(
                "position", self.fork_anim[fork_number]["start"]
            )
        else:
            start = self.fork_positions[fork_number]

        self.fork_anim[fork_number] = {
            "start": start,
            "end": destination,
            "step": 0,
            "total": 15,
            "returning": returning,
            "position": start
        }

    def ensure_animation(self):
        if self.fork_anim and self.animation_id is None:
            self.animation_id = self.root.after(25, self.animate_forks)

    def animate_forks(self):
        self.animation_id = None
        finished = []

        for fork_number, animation in list(self.fork_anim.items()):
            animation["step"] += 1
            progress = min(animation["step"] / animation["total"], 1.0)
            smooth = progress * progress * (3 - 2 * progress)

            sx, sy = animation["start"]
            ex, ey = animation["end"]
            animation["position"] = (
                sx + (ex - sx) * smooth,
                sy + (ey - sy) * smooth
            )

            if progress >= 1:
                finished.append(fork_number)

        for fork_number in finished:
            animation = self.fork_anim.pop(fork_number)
            if animation["returning"]:
                self.forks[fork_number] = None

        # A philosopher starts eating only after both forks reach their hands.
        for i in range(5):
            if self.states[i] == "Picking up":
                needed = (i, (i - 1) % 5)
                if all(k not in self.fork_anim for k in needed):
                    self.states[i] = "Eating"
                    self.timers[i] = 4
                    self.status.config(
                        text=f"P{i} has both forks and is eating."
                    )

        # Finish the return state once both forks are back on the table.
        for i in range(5):
            if self.states[i] == "Returning":
                needed = (i, (i - 1) % 5)
                if all(self.forks[k] is None for k in needed):
                    self.states[i] = "Thinking"

        self.draw_scene()
        self.ensure_animation()

    def draw_fork(self, x, y, occupied):
        color = "#d94b3d" if occupied else "#d49b22"
        self.canvas.create_line(
            x, y + 13, x, y - 10,
            fill=color, width=5, capstyle=tk.ROUND
        )
        for offset in (-8, -3, 3, 8):
            self.canvas.create_line(
                x + offset, y - 10, x + offset, y - 22,
                fill=color, width=2
            )

    def draw_person(self, i, x, y):
        state = self.states[i]
        shirt_colors = {
            "Thinking": "#52a879",
            "Hungry": "#e8b83e",
            "Picking up": "#e8b83e",
            "Eating": "#438ad1",
            "Returning": "#438ad1",
            "Deadlocked": "#d9534f"
        }
        skin = "#f3c49c"

        # Chair, body, head and hair.
        self.canvas.create_oval(
            x - 43, y - 42, x + 43, y + 43,
            fill="#a77b55", outline="#70452e", width=4
        )
        self.canvas.create_oval(
            x - 25, y - 7, x + 25, y + 44,
            fill=shirt_colors[state], outline="#563a2c", width=2
        )
        self.canvas.create_oval(
            x - 20, y - 49, x + 20, y - 9,
            fill=skin, outline="#563a2c", width=2
        )
        self.canvas.create_arc(
            x - 20, y - 52, x + 20, y - 10,
            start=0, extent=180, style=tk.ARC,
            outline="#493326", width=6
        )

        # Eyes and mouth.
        self.canvas.create_oval(
            x - 10, y - 33, x - 6, y - 29, fill="black"
        )
        self.canvas.create_oval(
            x + 6, y - 33, x + 10, y - 29, fill="black"
        )
        self.canvas.create_arc(
            x - 7, y - 26, x + 7, y - 16,
            start=200, extent=140, style=tk.ARC,
            outline="#6b382a", width=2
        )

        # Draw arms holding any fork owned by this philosopher.
        for fork_number in (i, (i - 1) % 5):
            if self.forks[fork_number] == i:
                hx, hy = self.hand_position(i, fork_number)
                self.canvas.create_line(
                    x, y + 8, hx, hy,
                    fill=skin, width=8, capstyle=tk.ROUND
                )
                self.canvas.create_oval(
                    hx - 5, hy - 5, hx + 5, hy + 5,
                    fill=skin, outline=""
                )

        self.canvas.create_text(
            x, y + 59, text=f"P{i} - {state}",
            fill="#543522", font=("Arial", 9, "bold")
        )

    def draw_scene(self):
        self.canvas.delete("all")

        self.canvas.create_text(
            475, 17, text=f"CURRENT MODE: {self.mode.upper()}",
            fill="#633d25", font=("Arial", 12, "bold")
        )

        # Table shadow and wooden tabletop.
        self.canvas.create_oval(
            self.cx - 180, self.cy - 155,
            self.cx + 180, self.cy + 155,
            fill="#bca58a", outline=""
        )
        self.canvas.create_oval(
            self.cx - 180, self.cy - 165,
            self.cx + 180, self.cy + 145,
            fill="#a66b3f", outline="#70452e", width=7
        )
        self.canvas.create_oval(
            self.cx - 155, self.cy - 140,
            self.cx + 155, self.cy + 120,
            outline="#d9a16e", width=3
        )

        self.canvas.create_text(
            self.cx, self.cy - 10, text="DINING\nTABLE",
            font=("Arial", 21, "bold"),
            fill="#fff1d6", justify="center"
        )
        self.canvas.create_text(
            self.cx, self.cy + 49,
            text="5 PHILOSOPHERS  |  5 FORKS",
            font=("Arial", 9, "bold"), fill="#fff1d6"
        )

        # Draw people before forks so forks remain visible.
        for i, (x, y) in enumerate(self.people):
            self.draw_person(i, x, y)

        for i, (base_x, base_y) in enumerate(self.fork_positions):
            if i in self.fork_anim:
                x, y = self.fork_anim[i]["position"]
            else:
                x, y = base_x, base_y

            self.draw_fork(x, y, self.forks[i] is not None)
            owner = self.forks[i]
            label = f"P{owner}" if owner is not None else "FREE"
            label_color = "#b94040" if owner is not None else "#f5d27a"
            self.canvas.create_text(
                x + 17, y + 5, text=label,
                fill=label_color, font=("Arial", 8, "bold")
            )

        self.canvas.create_text(
            475, 495,
            text="GREEN: THINKING   YELLOW: HUNGRY   "
                 "BLUE: EATING   RED: DEADLOCK",
            fill="#633d25", font=("Arial", 9, "bold")
        )

    def cancel_timers(self):
        if self.simulation_id is not None:
            self.root.after_cancel(self.simulation_id)
            self.simulation_id = None
        if self.animation_id is not None:
            self.root.after_cancel(self.animation_id)
            self.animation_id = None

    def select_mode(self, mode):
        self.running = False
        self.cancel_timers()

        self.mode = mode
        self.tick = 0
        self.states = ["Thinking"] * 5
        self.forks = [None] * 5
        self.timers = [0] * 5
        self.meals = [0] * 5
        self.admitted = set()
        self.fork_anim = {}

        if mode == "Deadlock":
            # Each philosopher takes their clockwise fork and waits
            # forever for the other one.
            for i in range(5):
                self.forks[i] = i
                self.states[i] = "Deadlocked"
                self.move_fork(i, self.hand_position(i, i))
            self.status.config(
                text="DEADLOCK: Every philosopher holds one fork "
                     "and waits for the other fork."
            )
            self.ensure_animation()
        elif mode == "Semaphore":
            self.status.config(
                text="Semaphore mode: at most four philosophers may "
                     "try to acquire forks at once."
            )
        else:
            self.status.config(
                text="Normal mode: philosophers pick up and return "
                     "both adjacent forks."
            )

        self.update_stats()
        self.draw_scene()

    def start(self):
        if self.mode == "Deadlock":
            self.status.config(
                text="Deadlock is intentionally stuck. Choose NORMAL "
                     "MODE or SEMAPHORE MODE to run again."
            )
            return

        if not self.running:
            self.running = True
            self.status.config(text=f"{self.mode} mode is running.")
            self.ensure_animation()
            self.update_simulation()

    def pause(self):
        self.running = False
        self.cancel_timers()
        if self.mode != "Deadlock":
            self.status.config(text="Simulation paused.")

    def reset(self):
        self.running = False
        self.cancel_timers()
        self.mode = "Normal"
        self.tick = 0
        self.states = ["Thinking"] * 5
        self.forks = [None] * 5
        self.timers = [0] * 5
        self.meals = [0] * 5
        self.admitted = set()
        self.fork_anim = {}
        self.status.config(
            text="Reset complete. Choose a mode and press START."
        )
        self.update_stats()
        self.draw_scene()

    def return_forks(self, philosopher):
        needed = (philosopher, (philosopher - 1) % 5)
        self.states[philosopher] = "Returning"

        for fork_number in needed:
            self.move_fork(
                fork_number,
                self.fork_positions[fork_number],
                returning=True
            )
        self.ensure_animation()

    def update_stats(self):
        self.stats.config(
            text=f"Total meals served: {sum(self.meals)}"
        )

    def update_simulation(self):
        self.simulation_id = None
        if not self.running:
            return

        self.tick += 1

        # Philosophers who have finished eating return both forks.
        for i in range(5):
            if self.states[i] == "Eating":
                self.timers[i] -= 1
                if self.timers[i] <= 0:
                    self.meals[i] += 1
                    self.status.config(
                        text=f"P{i} finished eating and is returning forks."
                    )
                    self.return_forks(i)
                    self.admitted.discard(i)

        # Randomly make one thinking philosopher hungry.
        if self.tick % 2 == 1:
            candidates = [
                i for i in range(5)
                if self.states[i] == "Thinking"
            ]
            if candidates:
                i = random.choice(candidates)
                self.states[i] = "Hungry"
                self.status.config(
                    text=f"P{i} is hungry and requesting two forks."
                )

        # Four-permit admission rule for semaphore mode.
        if self.mode == "Semaphore":
            for i in range(5):
                if (
                    self.states[i] == "Hungry"
                    and i not in self.admitted
                    and len(self.admitted) < 4
                ):
                    self.admitted.add(i)

        # Acquire both adjacent forks together, then animate their movement.
        for i in range(5):
            allowed = (
                self.mode == "Normal" or i in self.admitted
            )
            if self.states[i] == "Hungry" and allowed:
                needed = (i, (i - 1) % 5)
                if all(self.forks[k] is None for k in needed):
                    for fork_number in needed:
                        self.forks[fork_number] = i
                        self.move_fork(
                            fork_number,
                            self.hand_position(i, fork_number)
                        )
                    self.states[i] = "Picking up"
                    self.ensure_animation()

        self.update_stats()
        self.draw_scene()

        if self.mode == "Semaphore":
            self.status.config(
                text=f"Semaphore active: {len(self.admitted)}/4 permits "
                     "currently allocated."
            )

        self.simulation_id = self.root.after(
            1000, self.update_simulation
        )

    def close(self):
        self.running = False
        self.cancel_timers()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = DiningRestaurant(root)
    root.mainloop()