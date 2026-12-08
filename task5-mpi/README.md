# Task 5: High-Performance LINPACK (HPL) and MPI

**Owner:** Kubilay (backup for Task 4: Monitoring)

## Goal

Measure the computing performance and the scalability of our Raspberry Pi cluster.

- Deploy MPI on the cluster (Open MPI on all Pis)
- Run the HPL benchmark and report the performance in GFLOPS
- Show the scalability of the worker nodes with two MPI examples:
  - Monte Carlo estimation of Pi (little communication)
  - Matrix multiplication (a lot of communication)
- Explain the results with Amdahl's law and Gustafson's law
- Analyze the achievable performance and the relevant bottlenecks
- Monitor the resource utilization with free, top, htop, iostat, netstat, vmstat and iotop

## Status (8 Dec 2026)

All measurements on the cluster are finished. The analysis (tables, charts, text) exists as a draft. Its numbers were recalculated from the raw data on 8 Dec; my own review of the text is still open. Next: documentation and poster.

| Step | Status |
|---|---|
| MPI setup and hello world | done (31 Oct): Open MPI and mpi4py on all 9 Pis, hello world with 32 processes |
| Example 1: Monte Carlo Pi | measured (14 Nov): 150 valid runs |
| Example 2: Matrix multiplication | measured (14 Nov): 150 valid runs |
| HPL benchmark | measured (14 Nov): see results below |
| Extra tests | done (14 to 18 Nov): placement of the processes, phase times of the matrix example, cache test, theoretical peak performance |
| Analysis (speedup, Amdahl, Gustafson) | draft: speedup tables and charts from `code/analyze.py`, my review of the text is still open |
| Documentation and poster | draft in progress, until 2027-01-14 |

## Results

HPL (block size NB 64, reduction factor R = 0.7 as in Baun 2016, eq. 2, so the matrix uses about 50 % of the memory; at least 5 valid runs per row):

| Workers | Processes | GFLOPS (mean) | Speedup | Parallel efficiency |
|---|---|---|---|---|
| 1 | 4 | 5.219 | 1.00 | 1.00 |
| 2 | 8 | 7.324 | 1.40 | 0.70 |
| 4 | 16 | 11.895 | 2.28 | 0.57 |
| 8 | 32 | 19.597 | 3.75 | 0.47 |

Monte Carlo Pi, speedup from the wall-clock time (1, 2, 4 processes on one worker, then 2, 4, 8 workers):

| Points | 2 | 4 | 8 | 16 | 32 |
|---|---|---|---|---|---|
| 10^6 | 1.03 | 0.86 | 0.80 | 0.74 | 0.73 |
| 10^7 | 1.17 | 1.08 | 1.19 | 1.24 | 1.25 |
| 10^8 | 1.49 | 1.93 | 2.91 | 3.88 | 4.85 |
| 10^9 | 1.68 | 2.45 | 4.65 | 8.47 | 14.21 |

Amdahl and Gustafson in these numbers:

- **Amdahl's law:** the start of an MPI job takes about 2 s and cannot be parallelized. With 10^6 points it is 90 % of the run time, so more processes do not help (speedup 0.73 with 32 processes). With 10^9 points it is about 1 %, and the speedup reaches 14.21.
- **Gustafson's law:** the larger the problem, the better it scales. With a problem that grows with the number of processes (5 × 10^7 points per process) the scaled speedup is 19.5 with 32 processes. On the same 8 workers, relative to one worker: 2.5 for the fixed problem with 10^8 points, 7.7 for the growing problem.

All speedup tables are in `messungen/CC_T5_Auswertung.csv`, the charts are created by `code/analyze.py`.

Findings:

- **Monte Carlo** scales almost ideally across Pis (1 process per Pi: speedup 2.00 with 2 Pis, 3.95 with 4 Pis), but much less inside one Pi (1.60 with 2 cores, 2.49 with 4 cores). The cores of one Pi 3 slow each other down through the shared access to the main memory: in a cache test with small chunks, whose data fits into the shared 512 KB L2 cache, 4 processes on one Pi reach a speedup of 3.19 instead of 2.30 (internal time, `pi_mpi_chunk.py`, 2026-11-18). The Raspberry Pi 3 cluster in the lecture shows the same pattern (Baun, slide set 1, slide 51: speedup 2.57 with 4 cores on one node).
- **Matrix multiplication** (n = 3072) gets slower again with more workers: 33.1 s with 1 process, 17.3 s with 2 and 4, 22.6 s with 8, 33.1 s with 16 and 32. netstat shows why: rank 0 sends matrix B through a single 100 Mbit/s link. Measured phase times: with 32 processes 93 % of the run time is communication. The network is the bottleneck, and a growing problem size does not help this program.
- **HPL** reaches a speedup of 3.75 with 8 workers. The share of CPU time spent in the operating system kernel rises from 1 % with 1 worker to 23 % with 8 workers (`vmstat`), so the 100 Mbit/s network limits HPL as well.
- **Theoretical peak:** a microbenchmark (`fma_peak.c`, 2026-11-18) measured 3.97 floating-point operations per cycle on one core of a Pi 3. With 4 operations per cycle, 4 cores and 1.2 GHz the theoretical peak is 19.2 GFLOPS per worker and 153.6 GFLOPS for 8 workers. HPL reaches 27 % of it with 1 worker and 13 % with 8 workers.
- **Heat:** without a fan the Pi 3 throttle above 80 °C under HPL. With one 120 mm USB fan the maximum was 62 °C.

## Measurement method

- 1, 2, 4 processes on one worker, then 8, 16, 32 processes on 2, 4, 8 workers (4 per worker). The master (Pi 4) starts the jobs but does not compute.
- Fixed problem sizes (Pi: 10^6 to 10^9 points, matrix: 512 to 3072) and a problem size that grows with the number of processes (Gustafson)
- 5 runs per configuration, mean value, wall clock time and `MPI_Wtime`
- A run is valid only if no worker throttled or had undervoltage during the run (HPL: also PASSED)
- Monitoring on every worker during each run: free, top, iostat, netstat and vmstat are logged automatically; htop and iotop are captured as screenshots during selected runs
- MPI traffic only over the wired network of the local switch (`eth0`); graphical desktop switched off on the workers during the measurement series (it was on during the control run with one process per Pi and during the cache test, which also ran without the fan)

## Hardware and software

- Master node: Raspberry Pi 4 (8 GB), MPI master
- Worker nodes: 8x Raspberry Pi 3 Model B (4 cores, 1.2 GHz, about 905 MB usable RAM), 32 cores in total
- Network: 24-port Gigabit switch, but the Pi 3 only has 100 Mbit/s Ethernet (measured with iperf3: 94 Mbit/s)
- Cooling: one 120 mm USB fan on the highest level in front of both towers
- Software: Debian 13 (64 bit), Open MPI 5.0.7, mpi4py 4.0.3, NumPy 2.2.4, HPL 2.3 with OpenBLAS 0.3.29

## Folder structure

- `code/`: scripts
  - `pi_mpi.py`, `matrix_mpi.py`: the two MPI examples
  - `hpl_series.sh`, `hpl_monitor.sh`, `hpl_problem_size.py`: HPL runs and monitoring
  - `examples_series.sh`, `run_series_chain.sh`, `control_placement.sh`: measurement series for the examples
  - `matrix_mpi_phases.py`, `matrix_phases.sh`: matrix example with separate times for distributing, computing and collecting
  - `pi_mpi_chunk.py`, `chunk_size_test.sh`: cache test (Pi example with smaller chunks, all processes on one worker)
  - `fma_peak.c`: microbenchmark for the theoretical peak performance of one core
  - `analyze.py`: evaluation (mean values, speedup, efficiency, charts); needs matplotlib
  - `demo_pi.sh`: live demo (Pi with 1 vs. 32 processes)
  - `install_packages.sh`, `journal_persistent.sh`, `hosts_workers.mpi`: cluster setup
  - `hello.py`, `pi_serial.py`: first tests
- `messungen/` (German for "measurements"):
  - `CC_T5_Messungen.csv`: all runs; the note column contains `valid=yes` or `valid=no` and `quelle=` (source folder)
  - `CC_T5_Auswertung.csv`: mean values, speedup and efficiency of every configuration (written by `analyze.py`)
  - `CC_T5_Netzwerk.csv`: network baseline (iperf3)
  - `rohdaten/` (raw data): results and logs from the cluster
- The documentation follows after my review.

## Note on AI use

I worked on this task myself and used an AI assistant (Claude) as support.

- **My work:** I built the cluster (cabling, power supply, cooling), did the first setup of six of the nine Pis, distributed the SSH keys and ran all commands with root rights. I solved the power problems by changing cables and ports, recorded the htop and iotop screenshots and the demo video, wrote the first Pi program without MPI (`pi_serial.py`) and made the decisions. My questions and corrections led to improvements, for example the additional measurement of the theoretical peak performance.
- **Together with AI:** Claude and I wrote the two MPI programs (`pi_mpi.py`, `matrix_mpi.py`) together: in most cases I first tried it myself, then compared my attempt with Claude's solution and mostly used Claude's version. We also planned and ran the measurement series and tracked down errors together.
- **AI support:** Claude wrote the scripts, the additional test programs and the evaluation and drafted the texts, on my instructions and based on my decisions.
- **Check:** All results come from real measurements on our cluster. The result tables were recalculated from the raw data in a second, independent way, also with AI support. My own review of code and texts is still open and will be finished before the submission.
