// Fixed BRIO view of the four SQ Motion programs. Return only the robot's
// projected position (0..14), or -1 when the lane cannot be isolated.
using System;

namespace RetroNSQ
{
    public static class MotionMeter
    {
        public static double Locate(byte[] pixels, int width, int height, string system, bool crop)
        {
            if (pixels == null || width <= 0 || height <= 0 || width > 4096 || height > 2304 ||
                (long)width * height * 4 != pixels.Length)
                throw new ArgumentException("Expected a complete BGRA frame.");
            if (crop ? (width != 1278 || height != 892) : (width != 1920 || height != 1080))
                throw new ArgumentException("Motion requires the calibrated 1920 by 1080 BRIO view.");
            bool gb = system == "GB" || system == "GBC";
            if (!gb && system != "NES" && system != "SNES")
                throw new ArgumentException("Choose the SQ Motion program on screen.");

            // Coordinates measured on the 620-wide preview from -WideMenu
            // -LeftMarginPercent 7. Only inspect the lane and the rail below.
            const double scale = 1278.0 / 620;
            int ox = crop ? 0 : 237, oy = crop ? 0 : 76;
            double x0 = gb ? 147.7 : (system == "NES" ? 199.2 : 196.5);
            double x7 = gb ? 311.5 : 310.0;
            double x14 = gb ? 465.8 : (system == "NES" ? 417.4 : 419.9);
            int start = (int)((x0 - 22) * scale);
            int end = (int)((x14 + 22) * scale);
            double[] lane = new double[end - start];
            double[] rail = new double[end - start];
            for (int x = start; x < end; ++x)
            {
                int mid = oy + (int)Math.Round((gb ? 305.0 : 296.5) * scale - 0.101 * x);
                int line = mid + (int)Math.Round((gb ? 30 : 17) * scale);
                for (int y = mid - 12; y <= mid + 12; ++y)
                {
                    int i = 4 * (y * width + ox + x);
                    lane[x - start] += 0.032 * pixels[i + 1] + 0.008 * pixels[i + 2];
                }
                for (int y = line - 8; y <= line + 8; ++y)
                {
                    int i = 4 * (y * width + ox + x);
                    rail[x - start] = Math.Max(rail[x - start],
                        0.8 * pixels[i + 1] + 0.2 * pixels[i + 2]);
                }
            }

            // Exposure and white balance vary between openings of the camera.
            double[] sorted = (double[])lane.Clone();
            Array.Sort(sorted);
            double background = sorted[sorted.Length / 2];
            double peak = sorted[sorted.Length - 6] - background;
            if (peak < 32) return -1;
            double sum = 0, weight = 0, square = 0;
            int hits = 0, span = 0;
            for (int x = start; x < end; ++x)
            {
                double u = x / scale;
                if (u > x0 + 5 && u < x14 - 5)
                {
                    ++span;
                    if (rail[x - start] > background + 23) ++hits;
                }
                double contrast = Math.Max(0, lane[x - start] - background - peak * 0.34);
                sum += u * contrast;
                square += u * u * contrast;
                weight += contrast;
            }
            if (hits < 0.75 * span || weight < peak * 5) return -1;
            double center = sum / weight;
            double variance = square / weight - center * center;
            if (variance < 5 || variance > (gb ? 300 : 151)) return -1;

            // Fit a 1-D perspective transform at the three labelled ticks.
            double ratio = (x14 - x0) / (x7 - x0);
            double c = (2 - ratio) / (14 * (ratio - 1));
            double b = (x7 - x0) * (1 + 7 * c) / 7;
            double tick = (center - x0) / (b - c * (center - x0));
            if (tick < -0.45 || tick > 14.45) return -1;
            return Math.Round(Math.Max(0, Math.Min(14, tick)), 2);
        }
    }
}
