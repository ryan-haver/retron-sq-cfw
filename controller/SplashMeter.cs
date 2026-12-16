// Estimate the visible interval at the fixed SQ bench position. No frame
// references leave Observe. The first and last matching samples bound the
// observed span, which can be shorter than the actual display interval.
using System;

namespace RetroNSQ
{
    public sealed class SplashMeter
    {
        public bool Ready { get; private set; }
        public int Hits { get; private set; }
        public double MaxGap { get; private set; }
        public double Span { get { return last - first; } }
        private double first, last, previous = -1;
        private int misses;

        public bool Observe(double seconds, byte[] bgra, int width, int height)
        {
            if (bgra == null || width < 16 || height < 16 || width > 16384 || height > 16384 ||
                (long)width * height * 4 != bgra.Length)
                throw new ArgumentException("Expected a complete BGRA frame.");
            if (Double.IsNaN(seconds) || Double.IsInfinity(seconds) ||
                seconds < 0 || seconds <= previous)
                throw new ArgumentException("Frame times must increase.");
            double gap = seconds - previous;
            previous = seconds;
            if (gap > 0.5 && Hits >= 3)
                throw new InvalidOperationException("Camera dropped frames during the logo.");

            // The upper letters are cyan, the lower word is gold. Sample
            // only the middle of the monitor, away from the desk and bezel.
            int cyan = 0, gold = 0, total = 0, step = Math.Max(1, width / 210);
            for (int y = height * 23 / 100; y < height * 76 / 100; y += step)
            for (int x = width * 32 / 100; x < width * 67 / 100; x += step)
            {
                int i = 4 * (y * width + x);
                int b = bgra[i], g = bgra[i + 1], r = bgra[i + 2];
                total++;
                if (y < height * 54 / 100 && g > 70 && b > 60 && g > r + 31 && b > r + 32) cyan++;
                if (y > height * 45 / 100 && r > 92 && g > 45 && r > b + 52 && g > b + 20) gold++;
            }
            // The diagnostic's highlighted buttons can also have both
            // colors. Require substantial coverage of both logo regions.
            bool match = 10000L * Math.Min(cyan, gold) >= 850L * total;
            if (!Ready)
            {
                misses = match || gap > 0.5 ? 0 : misses + 1;
                Ready = misses >= 2;
                return false;
            }
            if (match)
            {
                if (gap > 0.5)
                    throw new InvalidOperationException("Logo onset was not observed continuously.");
                if (Hits == 0) first = seconds;
                last = seconds;
                Hits++;
                misses = 0;
                MaxGap = Math.Max(MaxGap, gap);
            }
            else if (Hits < 3)
            {
                Hits = 0;
                first = last = MaxGap = 0;
            }
            else
            {
                MaxGap = Math.Max(MaxGap, gap);
                if (++misses >= 3) return true;
            }
            return false;
        }
    }
}
