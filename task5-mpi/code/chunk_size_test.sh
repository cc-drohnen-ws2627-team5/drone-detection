#!/bin/bash
# Cache test for Task 5 (steps 8 and 9, bottleneck inside one worker).
# Question: the control measurement (control_placement.sh) showed that 2 and 4 processes on one
# Raspberry Pi 3 slow each other down (Monte Carlo with 10^9 points, internal speedup 1.60 and 2.49
# on worker1, but 2.00 and 3.95 with one process per worker). Is the shared memory interface the cause?
# pi_mpi.py works in steps of 10^6 points: every array has 8 MB, far more than the 512 KB L2 cache
# that the four cores share, so all data goes through the memory interface. pi_mpi_chunk.py does the
# same work in smaller steps. If 2 and 4 processes on worker1 scale much better with small steps,
# the memory interface is the bottleneck inside one worker.
# All runs on worker1 ("kompakt"), 1, 2 and 4 processes, several chunk sizes, interleaved, so that
# slow drifts affect all configurations alike. Same MPI options, monitoring (hpl_monitor.sh) and
# validity rule as examples_series.sh and control_placement.sh.
#
# Start on the master inside tmux (about 10 minutes with the defaults):
#   tmux new -d -s chunk 'bash /opt/mpi/chunk_size_test.sh'
# Short test first (a few seconds per run):
#   N=10000000 RUNS=1 bash /opt/mpi/chunk_size_test.sh
# Test of the logic without a cluster, prints the commands instead of running them:
#   DRY_RUN=1 OUT=/some/test/folder bash chunk_size_test.sh
export LC_ALL=C.UTF-8

N=${N:-100000000}                        # points; 10^8 take about 15 s with 1 process
PROCS=${PROCS:-"1 2 4"}                  # at most 4: all processes run on worker1
CHUNKS=${CHUNKS:-"1000000 16384 2048"}   # points per NumPy step; 1000000 is the value of pi_mpi.py
RUNS=${RUNS:-5}
DRY_RUN=${DRY_RUN:-0}
PROGRAM=/opt/mpi/pi_mpi_chunk.py
MONITOR=/opt/mpi/hpl/hpl_monitor.sh
MPI_OPTS="--mca btl_tcp_if_include eth0 --prtemca oob_tcp_if_include eth0 -x OPENBLAS_NUM_THREADS=1 -x OPENBLAS_CORETYPE=ARMV8 -x OMP_NUM_THREADS=1 -x LC_ALL"
HOSTS="worker1:4"                        # as "kompakt" in examples_series.sh

OUT=${OUT:-/opt/mpi/results/chunk_$(date +%Y-%m-%d_%H%M)}
mkdir -p "$OUT/logs"
CSV="$OUT/results.csv"
echo "datum,beispiel,messart,umgebung,worker,prozesse,problemgroesse,lauf,zeit_wall_s,zeit_intern_s,ergebnis,notiz" > "$CSV"
exec > >(tee -a "$OUT/series.log") 2>&1

# In DRY_RUN mode, only print the command
run() { if [ "$DRY_RUN" = 1 ]; then echo "DRY: $*"; else "$@"; fi; }

echo "Cache test started $(date), results in $OUT"
echo "N=$N PROCS=$PROCS CHUNKS=$CHUNKS RUNS=$RUNS DRY_RUN=$DRY_RUN"

for p in $PROCS; do
    if [ "$p" -gt 4 ]; then echo "Stopped: $p processes do not fit on worker1 (4 cores)"; exit 1; fi
    if [ $((N % p)) -ne 0 ]; then echo "Stopped: $N points cannot be split over $p processes"; exit 1; fi
done
for c in $CHUNKS; do
    if [ "$c" -lt 1 ]; then echo "Stopped: chunk $c is smaller than 1"; exit 1; fi
done

# Check before the measurement: same program on worker1, throttling state and load
if [ "$DRY_RUN" != 1 ]; then
    mpirun --version | head -1
    REF=$(md5sum "$PROGRAM" | cut -d' ' -f1)
    sum=$(ssh -o ConnectTimeout=5 worker1 "md5sum $PROGRAM" 2>/dev/null | cut -d' ' -f1)
    state=$(ssh -o ConnectTimeout=5 worker1 "vcgencmd get_throttled; uptime" 2>/dev/null | tr '\n' ' ')
    echo "worker1: ${state:-not reachable}"
    if [ "$sum" != "$REF" ]; then echo "Stopped: $PROGRAM on worker1 is missing or differs from the master"; exit 1; fi
    # One short run that is not recorded, so that the first real run does not pay for loading
    # Python and NumPy from the SD card (cold start, seen in the series with 10^6 points)
    mpirun --host "$HOSTS" -np 4 $MPI_OPTS python3 "$PROGRAM" 10000000 1 2048 > "$OUT/logs/warmup.out" 2>&1
    echo "warm-up run done: $(grep -c '^RESULT' "$OUT/logs/warmup.out") result line"
fi

# One run. Arguments: chunk, processes, run number
run_one() {
    local chunk=$1 p=$2 run=$3 s
    local seed=$((2026 + run))                                   # same seeds as the series
    local tag="chunk${chunk}_n${N}_p${p}_run${run}"
    mkdir -p "$OUT/logs/$tag"

    run ssh worker1 "bash $MONITOR start"

    local t0 t1
    t0=$(date +%s.%N)
    run mpirun --host "$HOSTS" -np "$p" $MPI_OPTS python3 "$PROGRAM" "$N" "$seed" "$chunk" > "$OUT/logs/$tag/mpirun.out" 2>&1
    t1=$(date +%s.%N)

    local valid=yes
    s=$(run ssh worker1 "bash $MONITOR stop")
    case $s in
        "throttle_now_s=0 "*) ;;
        *) valid=no ;;
    esac
    run rsync -a "worker1:/tmp/mon_*.log" "$OUT/logs/$tag/worker1/" 2>/dev/null

    local wall line t_int result
    wall=$(awk -v a="$t0" -v b="$t1" 'BEGIN {printf "%.3f", b - a}')
    line=$(grep -E "^RESULT" "$OUT/logs/$tag/mpirun.out" | head -1)
    t_int=$(echo "$line" | grep -o "time_s=[0-9.]*" | cut -d= -f2)
    result=$(echo "$line" | grep -o "pi=[0-9.]*" | cut -d= -f2)
    [ -z "$line" ] && valid=no
    echo "$(date +%F),monte_carlo_mpi,gegenprobe,cluster_pi3,1,$p,$N,$run,$wall,$t_int,$result,seed=$seed; chunk=$chunk; verteilung=kompakt; valid=$valid; worker1:$s" >> "$CSV"
    echo "$(date '+%H:%M:%S') $tag: wall ${wall} s, intern ${t_int:-?} s, valid=$valid"
}

for run in $(seq 1 "$RUNS"); do
    for chunk in $CHUNKS; do
        for p in $PROCS; do run_one "$chunk" "$p" "$run"; done
    done
done

TOTAL=$(( $(wc -l < "$CSV") - 1 ))
INVALID=$(grep -c "valid=no" "$CSV")
echo "Cache test finished $(date): $TOTAL runs, $INVALID not valid"
touch "$OUT/FINISHED"
