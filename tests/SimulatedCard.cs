// A seekable, in-memory SD card for tests/test_installer.ps1. The unallocated
// space before the relocated GPT has no storage and no Windows device handle.
using System;
using System.IO;
using System.Collections.Generic;

namespace RetronTests
{
    public sealed class SimulatedCard : Stream
    {
        private readonly Dictionary<long, byte[]> writes = new Dictionary<long, byte[]>();
        private readonly long size;
        private readonly string fault;
        private long position;

        public long Written { get; private set; }
        public long ReadBack { get; private set; }
        public byte[] Primary { get; private set; }
        public uint? EmptyMbrSignature { get; set; }
        public bool MbrRead { get; private set; }
        public bool Flushed { get; private set; }
        public bool Closed { get; private set; }
        public override bool CanRead { get { return !Closed; } }
        public override bool CanWrite { get { return !Closed; } }
        public override bool CanSeek { get { return !Closed; } }
        public override long Length { get { return size; } }
        public override long Position
        {
            get { return position; }
            set
            {
                if (value < 0 || value > size) throw new IOException("Invalid card position.");
                position = value;
            }
        }

        public SimulatedCard(long size, string fault)
        {
            this.size = size;
            this.fault = fault;
        }

        public override void Write(byte[] buffer, int offset, int count)
        {
            if (EmptyMbrSignature.HasValue && !MbrRead)
                throw new IOException("Attempted to write before checking the empty MBR.");
            if (Closed || Flushed || position + count > size || position % 512 != 0 || count % 512 != 0)
                throw new IOException("Unexpected write on simulated card.");
            if (fault == "write" && Written > 0) throw new IOException("Simulated write error.");
            // Preserve nonzero writes. Zero-filled image padding needs no byte array.
            byte[] data = null;
            for (int i = 0; i < count; i++)
            {
                if (buffer[offset + i] == 0) continue;
                data = new byte[count];
                Buffer.BlockCopy(buffer, offset, data, 0, count);
                break;
            }
            writes.Add(position, data);
            if (position == 0) Primary = data;
            Written += count;
            position += count;
        }

        public override void Flush()
        {
            if (fault == "flush") throw new IOException("Simulated flush error.");
            Flushed = true;
        }

        public override int Read(byte[] buffer, int offset, int count)
        {
            if (!Closed && !Flushed && EmptyMbrSignature.HasValue && !MbrRead &&
                Written == 0 && position == 0 && count == 512)
            {
                MbrRead = true;
                Array.Clear(buffer, offset, count);
                buffer[offset] = 0x33; // Windows writes bootstrap code on an empty MBR.
                Buffer.BlockCopy(BitConverter.GetBytes(EmptyMbrSignature.Value), 0, buffer, offset + 440, 4);
                buffer[offset + 510] = 0x55;
                buffer[offset + 511] = 0xaa;
                if (fault == "mbr-sector-id") buffer[offset + 440] ^= 1;
                if (fault == "mbr-sector-end") buffer[offset + 511] ^= 1;
                if (fault == "mbr-sector-used") buffer[offset + 509] = 1;
                if (fault == "mbr-sector-reserved") buffer[offset + 444] = 1;
                position += count;
                return fault == "mbr-sector-short" ? 511 : 512;
            }
            // The writer currently requests the same ranges it wrote. A gap
            // or a read before flushing is a test failure.
            byte[] data;
            if (Closed || !Flushed || !writes.TryGetValue(position, out data))
                throw new IOException("Read of an unflushed or unwritten range.");
            if (data == null) Array.Clear(buffer, offset, count);
            else Buffer.BlockCopy(data, 0, buffer, offset, count);
            if ((fault == "body" && position == 34 * 512) ||
                (fault == "compact-image" && position == 0) ||
                (fault == "compact-fat" && position == 286720000) ||
                (fault == "backup" && position == size - 33 * 512)) buffer[offset] ^= 1;
            ReadBack += count;
            position += count;
            return count;
        }

        protected override void Dispose(bool disposing)
        {
            Closed = true;
            writes.Clear();
            base.Dispose(disposing);
        }

        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override long Seek(long offset, SeekOrigin origin)
        {
            Position = (origin == SeekOrigin.Begin ? 0 : origin == SeekOrigin.Current ? position : size) + offset;
            return position;
        }
    }
}
