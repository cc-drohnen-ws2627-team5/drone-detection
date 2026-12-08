/*
 * Peak floating-point throughput of one CPU core (Task 5, Rpeak for HPL).
 *
 * Baun (2016, eq. 4) computes the theoretical peak performance as
 *     Rpeak = clock rate x cores x floating-point operations per cycle.
 * The operations per cycle of the Cortex-A53 (Raspberry Pi 3) are not given
 * in our sources, so this program measures them: it runs long chains of
 * independent fused multiply-add instructions and counts how many
 * double-precision operations one core completes per second.
 *
 * Two variants, both in double precision as HPL:
 *   vector: NEON instruction FMLA on 2 doubles (vfmaq_f64) = 4 operations
 *           (2 multiplications and 2 additions, counted like HPL counts them)
 *   scalar: FMADD on 1 double (vfma_f64 on a 1-element vector) = 2 operations
 * 12 independent accumulators hide the latency of one instruction, so the
 * result is limited by the throughput of the floating-point unit.
 *
 * Build on the master (same instruction set as the workers). -fno-tree-vectorize keeps
 * the compiler from packing the 12 scalar chains into vector instructions:
 *     gcc -O2 -mcpu=cortex-a53 -fno-tree-vectorize -o fma_peak fma_peak.c
 * Check the machine code: 24 "fmla ... .2d" and 24 "fmadd d..." in the two loops
 *     objdump -d fma_peak | grep -c -E "fmla.*\.2d"
 *     objdump -d fma_peak | grep -c -E "fmadd[[:space:]]+d"
 * Run on one core of a worker:   ./fma_peak            (default 100,000,000 iterations)
 * Run on all 4 cores at once:    for c in 0 1 2 3; do taskset -c $c ./fma_peak & done; wait
 */
#include <arm_neon.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

/* volatile: the compiler must not know these values. Otherwise it computes
   1.0 x 1e-12 in advance and replaces every multiply-add by a plain addition. */
static volatile double factor_b = 1.0, factor_c = 1e-12;

static double seconds(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + 1e-9 * t.tv_nsec;
}

int main(int argc, char **argv)
{
    long iters = argc > 1 ? atol(argv[1]) : 100000000L;
    double clock_ghz = argc > 2 ? atof(argv[2]) : 1.2;   /* Raspberry Pi 3: 1.2 GHz */

    /* ---- vector: 24 FMLA instructions per iteration on 12 accumulators ---- */
    /* Every chain starts with its own value (1, 2, ..., 12). With equal start values all
       chains compute the same numbers, and the compiler merges them into one chain. */
    double base = factor_b;
    float64x2_t b = vdupq_n_f64(factor_b), c = vdupq_n_f64(factor_c);
    float64x2_t a0 = vdupq_n_f64(base), a1 = vdupq_n_f64(base + 1), a2 = vdupq_n_f64(base + 2);
    float64x2_t a3 = vdupq_n_f64(base + 3), a4 = vdupq_n_f64(base + 4), a5 = vdupq_n_f64(base + 5);
    float64x2_t a6 = vdupq_n_f64(base + 6), a7 = vdupq_n_f64(base + 7), a8 = vdupq_n_f64(base + 8);
    float64x2_t a9 = vdupq_n_f64(base + 9), a10 = vdupq_n_f64(base + 10), a11 = vdupq_n_f64(base + 11);
    double t0 = seconds();
    for (long i = 0; i < iters; i++) {
        a0 = vfmaq_f64(a0, b, c); a1 = vfmaq_f64(a1, b, c); a2 = vfmaq_f64(a2, b, c);
        a3 = vfmaq_f64(a3, b, c); a4 = vfmaq_f64(a4, b, c); a5 = vfmaq_f64(a5, b, c);
        a6 = vfmaq_f64(a6, b, c); a7 = vfmaq_f64(a7, b, c); a8 = vfmaq_f64(a8, b, c);
        a9 = vfmaq_f64(a9, b, c); a10 = vfmaq_f64(a10, b, c); a11 = vfmaq_f64(a11, b, c);
        a0 = vfmaq_f64(a0, b, c); a1 = vfmaq_f64(a1, b, c); a2 = vfmaq_f64(a2, b, c);
        a3 = vfmaq_f64(a3, b, c); a4 = vfmaq_f64(a4, b, c); a5 = vfmaq_f64(a5, b, c);
        a6 = vfmaq_f64(a6, b, c); a7 = vfmaq_f64(a7, b, c); a8 = vfmaq_f64(a8, b, c);
        a9 = vfmaq_f64(a9, b, c); a10 = vfmaq_f64(a10, b, c); a11 = vfmaq_f64(a11, b, c);
    }
    double tv = seconds() - t0;
    float64x2_t sv = vaddq_f64(vaddq_f64(vaddq_f64(a0, a1), vaddq_f64(a2, a3)),
                               vaddq_f64(vaddq_f64(a4, a5), vaddq_f64(a6, a7)));
    sv = vaddq_f64(sv, vaddq_f64(vaddq_f64(a8, a9), vaddq_f64(a10, a11)));
    double ops_v = (double)iters * 24 * 4;   /* 24 FMLA x (2 multiplications + 2 additions) */

    /* ---- scalar: 24 FMADD instructions per iteration on 12 accumulators ---- */
    float64x1_t sb = vdup_n_f64(factor_b), sc = vdup_n_f64(factor_c);
    float64x1_t s0 = vdup_n_f64(base), s1 = vdup_n_f64(base + 1), s2 = vdup_n_f64(base + 2);
    float64x1_t s3 = vdup_n_f64(base + 3), s4 = vdup_n_f64(base + 4), s5 = vdup_n_f64(base + 5);
    float64x1_t s6 = vdup_n_f64(base + 6), s7 = vdup_n_f64(base + 7), s8 = vdup_n_f64(base + 8);
    float64x1_t s9 = vdup_n_f64(base + 9), s10 = vdup_n_f64(base + 10), s11 = vdup_n_f64(base + 11);
    t0 = seconds();
    for (long i = 0; i < iters; i++) {
        s0 = vfma_f64(s0, sb, sc); s1 = vfma_f64(s1, sb, sc); s2 = vfma_f64(s2, sb, sc);
        s3 = vfma_f64(s3, sb, sc); s4 = vfma_f64(s4, sb, sc); s5 = vfma_f64(s5, sb, sc);
        s6 = vfma_f64(s6, sb, sc); s7 = vfma_f64(s7, sb, sc); s8 = vfma_f64(s8, sb, sc);
        s9 = vfma_f64(s9, sb, sc); s10 = vfma_f64(s10, sb, sc); s11 = vfma_f64(s11, sb, sc);
        s0 = vfma_f64(s0, sb, sc); s1 = vfma_f64(s1, sb, sc); s2 = vfma_f64(s2, sb, sc);
        s3 = vfma_f64(s3, sb, sc); s4 = vfma_f64(s4, sb, sc); s5 = vfma_f64(s5, sb, sc);
        s6 = vfma_f64(s6, sb, sc); s7 = vfma_f64(s7, sb, sc); s8 = vfma_f64(s8, sb, sc);
        s9 = vfma_f64(s9, sb, sc); s10 = vfma_f64(s10, sb, sc); s11 = vfma_f64(s11, sb, sc);
    }
    double ts = seconds() - t0;
    double ss = vget_lane_f64(s0, 0) + vget_lane_f64(s1, 0) + vget_lane_f64(s2, 0) + vget_lane_f64(s3, 0)
              + vget_lane_f64(s4, 0) + vget_lane_f64(s5, 0) + vget_lane_f64(s6, 0) + vget_lane_f64(s7, 0)
              + vget_lane_f64(s8, 0) + vget_lane_f64(s9, 0) + vget_lane_f64(s10, 0) + vget_lane_f64(s11, 0);
    double ops_s = (double)iters * 24 * 2;   /* 24 FMADD x (1 multiplication + 1 addition) */

    /* The checksums keep the compiler from removing the loops
       (expected with the default 100,000,000 iterations: 156.0048 and 78.0024). */
    printf("vector FMLA (2 doubles): %.3f s, %.3f GFLOPS, %.2f operations per cycle at %.2f GHz, checksum %.6f\n",
           tv, ops_v / tv / 1e9, ops_v / tv / (clock_ghz * 1e9), clock_ghz,
           vgetq_lane_f64(sv, 0) + vgetq_lane_f64(sv, 1));
    printf("scalar FMADD (1 double): %.3f s, %.3f GFLOPS, %.2f operations per cycle at %.2f GHz, checksum %.6f\n",
           ts, ops_s / ts / 1e9, ops_s / ts / (clock_ghz * 1e9), clock_ghz, ss);
    return 0;
}
