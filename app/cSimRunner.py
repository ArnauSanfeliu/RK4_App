from time import perf_counter


class SimRunner:
    """The clock: decides when and how far the attached engines advance.

    It knows nothing about circuits or widgets, only a list of objects with
    .step(dt) and a real-time clock.

    speed = 1.0 -> 1 s real = 1 s of model time. 2, 4, 10 -> multiples.
    speed = None -> max: as fast as the CPU budget per frame allows.
    """

    MAX_MS = 12.0          # CPU budget per frame
    MAX_STEPS = 20000      # safety cut
    MAX_LAG = 0.25         # real seconds of delay that can be caught up
    MAX_PTS_PER_SEC = 240  # samples per real second in max mode

    def __init__(self, dt=0.05, solver='RK4'):
        self.engines = []
        self.running = False
        self.dt = dt
        self.speed = 1.0            # None = max
        self.solver = solver
        self.sample_every = 1
        self._last_tick = None
        self._since_sample = 0
        self.steps_per_sec = 0.0
        self._mark = (0.0, 0)
        self._owed = 0.0            # model time still to advance
        self.lagging = False
        self.stop_at = 0.0          # pause when t reaches this (0 = never)

    # --- engines ---
    def attach(self, engine):
        if engine not in self.engines:
            engine.solver = self.solver
            self.engines.append(engine)

    def detach(self, engine):
        if engine in self.engines:
            self.engines.remove(engine)

    def only(self, engine):
        """Run only this engine (the usual case: the selected circuit)."""
        self.engines = [engine] if engine is not None else []
        if engine is not None:
            engine.solver = self.solver
        self._clear_counters()

    def _clear_counters(self):
        """Reset the rate counters (otherwise steps/s goes negative after a reset)."""
        self._owed = 0.0
        self._since_sample = 0
        self._last_tick = None
        self._mark = (0.0, 0)
        self.steps_per_sec = 0.0
        self.lagging = False

    # --- transport ---
    def toggle(self):
        self.running = not self.running
        self._last_tick = None
        self._owed = 0.0

    def pause(self):
        self.running = False

    def reset(self):
        self.running = False
        for e in self.engines:
            e.reset()
        self._clear_counters()

    def set_solver(self, solver):
        self.solver = solver
        for e in self.engines:
            e.solver = solver

    # --- one exact step, to walk through a transient ---
    def step_once(self, on_sample=None):
        self.running = False
        self._advance(on_sample)

    # --- main loop ---
    def tick(self, on_sample=None):
        """Called once per frame. `on_sample` is called for every sample."""
        if not self.running or not self.engines:
            return
        now = perf_counter()
        if self._last_tick is None:
            self._last_tick = now
            return
        elapsed = now - self._last_tick
        self._last_tick = now
        deadline = now + self.MAX_MS / 1000.0
        n = 0

        if self.speed is None:
            # MAX: as many steps as fit, with decimated sampling
            self.sample_every = max(1, int(self.steps_per_sec / self.MAX_PTS_PER_SEC))
            while n < self.MAX_STEPS and self._advance(on_sample):
                n += 1
                if perf_counter() >= deadline:
                    break
            self.lagging = False
        else:
            # REAL TIME x speed
            self.sample_every = 1
            self._owed += elapsed * self.speed
            # If the computer cannot keep up, do not build an infinite debt
            self._owed = min(self._owed, max(self.MAX_LAG * self.speed, self.dt))
            while self._owed >= self.dt and n < self.MAX_STEPS:
                if not self._advance(on_sample):
                    break
                self._owed -= self.dt
                n += 1
                if perf_counter() >= deadline:
                    break
            self.lagging = self._owed >= 2 * self.dt

        mark_t, mark_n = self._mark
        if now - mark_t > 0.5:
            total = sum(e.steps for e in self.engines)
            self.steps_per_sec = (total - mark_n) / max(1e-6, now - mark_t)
            self._mark = (now, total)

    def _advance(self, on_sample):
        """One dt step on every engine, plus a sample when due.

        The run pauses when a step CROSSES `stop_at` (not when t >= stop_at),
        so that pressing Play afterwards keeps going."""
        t_before = self.engines[0].t if self.engines else 0.0
        alive = False
        for e in self.engines:
            if e.step(self.dt):
                alive = True
        if (self.stop_at > 0 and self.engines
                and t_before < self.stop_at <= self.engines[0].t + 1e-9):
            self.running = False
            alive = False
        self._since_sample += 1
        if self._since_sample >= self.sample_every:
            self._since_sample = 0
            if on_sample is not None:
                on_sample()
        return alive

    @property
    def error(self):
        """The first engine error, for the status bar."""
        for e in self.engines:
            if e.error:
                return e.error
        return None