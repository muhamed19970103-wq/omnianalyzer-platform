"""K-means checked against scikit-learn on the same data and seed."""

from __future__ import annotations

import numpy as np
import pytest
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score

from omni.analysis.cluster import kmeans


def blobs() -> list[list[float]]:
    """Three well-separated groups of points."""
    points: list[list[float]] = []
    for centre in ((0.0, 0.0), (10.0, 10.0), (20.0, 0.0)):
        for offset in (-1.0, 0.0, 1.0):
            points.append([centre[0] + offset, centre[1] + offset])
    return points


class TestKMeans:
    """The partition and the inertia are comparable with scikit-learn."""

    def test_the_inertia_is_close_to_scikit_learn(self) -> None:
        """On separated blobs both engines reach the same optimum."""
        points = blobs()
        mine = kmeans(points, 3, seed=7)
        theirs = KMeans(n_clusters=3, n_init=10, random_state=7).fit(np.array(points))
        assert mine.inertia == pytest.approx(float(theirs.inertia_), rel=1e-6)

    def test_the_partition_agrees_with_scikit_learn(self) -> None:
        """Label numbers may differ, so the partition is compared with the Rand index."""
        points = blobs()
        mine = kmeans(points, 3, seed=7)
        theirs = KMeans(n_clusters=3, n_init=10, random_state=7).fit(np.array(points))
        assert adjusted_rand_score(mine.labels, theirs.labels_) == pytest.approx(1.0)

    def test_the_same_seed_gives_the_same_clustering(self) -> None:
        """Reproducibility is the contract: two runs, one answer."""
        first = kmeans(blobs(), 3, seed=11)
        second = kmeans(blobs(), 3, seed=11)
        assert first.labels == second.labels
        assert first.centroids == second.centroids
        assert first.inertia == second.inertia

    def test_a_different_seed_may_differ_but_stays_valid(self) -> None:
        """Another seed is allowed to find another local optimum, never another shape."""
        clustering = kmeans(blobs(), 3, seed=99)
        assert len(set(clustering.labels)) == 3
        assert len(clustering.centroids) == 3

    def test_every_point_lands_in_the_nearest_centroid(self) -> None:
        """After convergence no point is closer to another centroid."""
        points = blobs()
        clustering = kmeans(points, 3, seed=3)
        for point, label in zip(points, clustering.labels, strict=True):
            own = sum((a - b) ** 2 for a, b in zip(point, clustering.centroids[label], strict=True))
            other = min(
                sum((a - b) ** 2 for a, b in zip(point, centre, strict=True))
                for index, centre in enumerate(clustering.centroids)
                if index != label
            )
            assert own <= other + 1e-9


class TestRefusals:
    """Impossible requests are refused with a reason."""

    def test_more_clusters_than_points_is_refused(self) -> None:
        """K cannot exceed the number of points."""
        with pytest.raises(ValueError, match="between one and the number of points"):
            kmeans([[1.0, 2.0]], 3)

    def test_mixed_widths_are_refused(self) -> None:
        """Points must live in the same space."""
        with pytest.raises(ValueError, match="same number of coordinates"):
            kmeans([[1.0, 2.0], [1.0]], 2)

    def test_an_empty_input_is_refused(self) -> None:
        """Nothing to cluster is not a clustering."""
        with pytest.raises(ValueError, match="at least one point"):
            kmeans([], 1)
