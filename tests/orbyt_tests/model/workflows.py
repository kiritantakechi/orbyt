"""The GitHub Actions workflows, read as data (.github/).

A run is more than its workflow's file: a job may call another workflow
of the repository, and stands then for that one's jobs, and a step may
use one of the repository's own actions, and stands for that one's
steps. ``Workflow.run_jobs`` and ``Job.steps`` follow both.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, cast

import yaml

from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.model.data import JSONObject

GITHUB = REPO_DIR / ".github"
WORKFLOWS = GITHUB / "workflows"
ACTIONS = GITHUB / "actions"
DEPENDABOT = GITHUB / "dependabot.yml"
# How a job names a workflow of the repository, and a step an action.
OWN_WORKFLOW = "./.github/workflows/"
OWN_ACTION = "./.github/actions/"


def read(path: Path) -> JSONObject:
    """Return a YAML file of ``.github/``."""
    return cast("JSONObject", yaml.safe_load(path.read_text(encoding="utf-8")))


def action_steps(name: str) -> list[JSONObject]:
    """Return the steps of the repository's own action ``name``."""
    return list(read(ACTIONS / name / "action.yml")["runs"]["steps"])


def _expanded(steps: list[JSONObject]) -> Iterator[JSONObject]:
    """Yield the steps, those of the repository's own actions too.

    An action's come after the step that uses it.
    """
    for step in steps:
        yield step
        if step.get("uses", "").startswith(OWN_ACTION):
            yield from _expanded(action_steps(step["uses"].removeprefix(OWN_ACTION)))


@dataclass(frozen=True, slots=True)
class Job:
    """One job, as its workflow defines it."""

    definition: JSONObject

    @property
    def text(self) -> str:
        """The definition as one text, to look for a word in."""
        return str(yaml.safe_dump(self.definition))

    @property
    def needs(self) -> list[str]:
        """The jobs of its workflow that it needs."""
        needs = self.definition.get("needs", [])
        return [needs] if isinstance(needs, str) else list(needs)

    @property
    def condition(self) -> str:
        """When it runs, empty without a condition."""
        return str(self.definition.get("if", ""))

    @property
    def called(self) -> str | None:
        """The name of the repository's workflow it calls."""
        uses = str(self.definition.get("uses", ""))
        if not uses.startswith(OWN_WORKFLOW):
            return None
        return uses.removeprefix(OWN_WORKFLOW).removesuffix(".yml")

    @property
    def own_steps(self) -> list[JSONObject]:
        """Its steps as its workflow lists them."""
        return list(self.definition.get("steps", []))

    @property
    def steps(self) -> list[JSONObject]:
        """Its steps, those of the repository's own actions too."""
        return list(_expanded(self.own_steps))

    @property
    def commands(self) -> list[str]:
        """What its steps run, in order."""
        return [step["run"] for step in self.steps if "run" in step]

    @property
    def prepares_runner(self) -> bool:
        """Whether it prepares its runner: it has the work volume."""
        return any(
            step.get("with", {}).get("prepare-runner") is True
            for step in self.using(f"{OWN_ACTION}nix")
        )

    def step(self, name: str) -> JSONObject:
        """Return the step of that name."""
        (step,) = [step for step in self.own_steps if step.get("name") == name]
        return step

    def using(self, action: str) -> list[JSONObject]:
        """Return the steps that use ``action``, at whatever commit."""
        return [
            step
            for step in self.own_steps
            if step.get("uses", "").partition("@")[0] == action
        ]


@dataclass(frozen=True, slots=True)
class Workflow:
    """One workflow, by its file's name."""

    name: str
    definition: JSONObject

    @classmethod
    def load(cls, name: str) -> Self:
        """Read ``.github/workflows/<name>.yml``."""
        return cls(name, read(WORKFLOWS / f"{name}.yml"))

    @classmethod
    def load_all(cls) -> list[Self]:
        """Read every workflow, in the order of their names."""
        return [cls.load(path.stem) for path in sorted(WORKFLOWS.glob("*.yml"))]

    @property
    def triggers(self) -> JSONObject:
        """The events it runs on, its key ``on``.

        YAML 1.1 reads the key as true.
        """
        return {str(key): value for key, value in self.definition.items()}["True"]

    @property
    def jobs(self) -> dict[str, Job]:
        """Its jobs, by their ids."""
        return {name: Job(job) for name, job in self.definition["jobs"].items()}

    @property
    def run_jobs(self) -> dict[str, Job]:
        """The jobs of a run, those of the workflows it calls too.

        A called workflow's go by ``<job that calls it>/<job>``, in
        that job's place.
        """
        jobs: dict[str, Job] = {}
        for name, job in self.jobs.items():
            if job.called is None:
                jobs[name] = job
            else:
                jobs |= {
                    f"{name}/{inner}": called
                    for inner, called in Workflow.load(job.called).run_jobs.items()
                }
        return jobs


def all_jobs() -> dict[str, Job]:
    """Return every job of every workflow, by ``<workflow>/<job>``."""
    return {
        f"{workflow.name}/{name}": job
        for workflow in Workflow.load_all()
        for name, job in workflow.jobs.items()
    }
