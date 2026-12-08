"""Variant of pi_mpi.py for the cache test (Task 5, bottleneck inside one worker).

Same program as pi_mpi.py (Monte Carlo approximation of pi with MPI) with one
difference: the number of points per NumPy step (chunk) can be given as the
third argument. With the default chunk of 1,000,000 points it does exactly the
same as pi_mpi.py. pi_mpi.py itself stays unchanged, because the measurement
series were made with it.

Why the chunk matters: with 1,000,000 points per step every array (x, y and
the intermediate results) has 8 MB. That is far more than the 512 KB L2 cache
that the four cores of a Raspberry Pi 3 share (lscpu on worker1), so all data
goes through the memory interface. With 2,048 points per step an array has
16 KB, and the arrays of four processes fit into the shared L2 cache together.
If 2 and 4 processes on one worker scale much better with small chunks, the
memory interface is the bottleneck inside one worker.

Local test (Mac, conda environment cc-mpi):
    mpiexec -n 2 python pi_mpi_chunk.py 1000000 2026 2048

Arguments: total number of points, optional seed (default 2026),
optional chunk = points per NumPy step (default 1,000,000 as in pi_mpi.py).
"""
import sys

import numpy as np
from mpi4py import MPI

CHUNK_DEFAULT = 1_000_000  # the fixed value of pi_mpi.py


def count_hits(rng, num_points, chunk):
    """Return how many of num_points random points fall into the quarter circle."""
    hits = 0
    remaining = num_points
    while remaining > 0:
        m = min(chunk, remaining)
        x = rng.random(m)
        y = rng.random(m)
        hits += int(np.count_nonzero(x * x + y * y <= 1.0))
        remaining -= m
    return hits


def main():
    comm = MPI.COMM_WORLD
    rank = comm.Get_rank()
    size = comm.Get_size()

    if len(sys.argv) < 2:
        if rank == 0:
            print("usage: mpiexec -n <processes> python pi_mpi_chunk.py <points> [seed] [chunk]")
        return
    n = int(sys.argv[1])
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 2026
    chunk = int(sys.argv[3]) if len(sys.argv) > 3 else CHUNK_DEFAULT
    if chunk < 1:
        if rank == 0:
            print(f"error: the chunk must be at least 1 point, not {chunk}")
        return
    if n % size != 0:
        if rank == 0:
            print(f"error: {n} points cannot be split evenly over {size} processes")
        return

    # Every process gets its own independent stream of random numbers (as in pi_mpi.py).
    rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(size)[rank])

    comm.Barrier()  # start the stopwatch on all processes at the same time
    t_start = MPI.Wtime()

    n_local = n // size
    local_hits = count_hits(rng, n_local, chunk)
    total_hits = comm.reduce(local_hits, op=MPI.SUM, root=0)
    if rank == 0:
        pi_estimate = 4 * total_hits / n

    t_end = MPI.Wtime()  # the internal time includes collecting the results

    if rank == 0:
        t_intern = t_end - t_start
        error = abs(pi_estimate - np.pi)
        print(f"Pi is about {pi_estimate:.8f} (error {error:.2e}), "
              f"{n} points, {size} processes, chunk {chunk}, {t_intern:.4f} seconds")
        # One line for the measurement script (easy to parse)
        print(f"RESULT processes={size} points={n} chunk={chunk} pi={pi_estimate:.10f} "
              f"time_s={t_intern:.6f}")


if __name__ == "__main__":
    main()
