"""K-means clustering with a seeded, reproducible initialisation.

The initialisation is k-means++ driven by `random.Random(seed)`, so the same seed
gives the same centroids and the same labels on every machine. The tests compare
the inertia and the partition against scikit-learn on the same data and seed.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Clustering:
    """Labels, centroids and inertia of one clustering."""

    labels: tuple[int, ...]
    centroids: tuple[tuple[float, ...], ...]
    inertia: float
    iterations: int
    seed: int

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "labels": list(self.labels),
            "centroids": [[round(value, 10) for value in centroid] for centroid in self.centroids],
            "inertia": round(self.inertia, 10),
            "iterations": self.iterations,
            "seed": self.seed,
        }


def _distance(first: Sequence[float], second: Sequence[float]) -> float:
    """Squared Euclidean distance, which is what k-means minimises."""
    return math.fsum((a - b) ** 2 for a, b in zip(first, second, strict=True))


def _centroid(points: Sequence[Sequence[float]]) -> tuple[float, ...]:
    """The mean point of a cluster."""
    count = len(points)
    return tuple(
        math.fsum(point[index] for point in points) / count for index in range(len(points[0]))
    )


def kmeans(
    points: Sequence[Sequence[float]], k: int, *, seed: int = 0, max_iterations: int = 100
) -> Clustering:
    """Cluster points into k groups with k-means++ seeding and Lloyd iterations."""
    data = [[float(value) for value in point] for point in points]
    if not data:
        raise ValueError("clustering needs at least one point")
    if k < 1 or k > len(data):
        raise ValueError("k must be between one and the number of points")
    width = {len(point) for point in data}
    if len(width) != 1:
        raise ValueError("every point must have the same number of coordinates")
    generator = random.Random(seed)
    centroids: list[list[float]] = [list(data[generator.randrange(len(data))])]
    while len(centroids) < k:
        distances = [min(_distance(point, centre) for centre in centroids) for point in data]
        total = math.fsum(distances)
        if total <= 0:
            centroids.append(list(data[generator.randrange(len(data))]))
            continue
        target = generator.random() * total
        running = 0.0
        chosen = len(data) - 1
        for index, distance in enumerate(distances):
            running += distance
            if running >= target:
                chosen = index
                break
        centroids.append(list(data[chosen]))

    labels = [0] * len(data)
    iterations = 0
    for _ in range(max_iterations):
        iterations += 1
        changed = False
        for index, point in enumerate(data):
            nearest = min(range(k), key=lambda cluster: _distance(point, centroids[cluster]))
            if labels[index] != nearest:
                labels[index] = nearest
                changed = True
        groups: list[list[Sequence[float]]] = [[] for _ in range(k)]
        for index, point in enumerate(data):
            groups[labels[index]].append(point)
        for cluster in range(k):
            if groups[cluster]:
                centroids[cluster] = list(_centroid(groups[cluster]))
        if not changed:
            break
    inertia = math.fsum(
        _distance(point, centroids[labels[index]]) for index, point in enumerate(data)
    )
    return Clustering(
        labels=tuple(labels),
        centroids=tuple(tuple(centre) for centre in centroids),
        inertia=inertia,
        iterations=iterations,
        seed=seed,
    )
