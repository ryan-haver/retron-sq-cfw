"""Extract the two original SQ test programs and generate the four optional panels."""
import argparse
import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from read_sq_reports import Reports
from release_image import require, verify
from sq_patterns import publish


GAME_SHA = "5e9d08e37b1bb9891703f873d087dfdd2827b1041c45f616803522c14cb6d093"


def originals(image):
    """Only the two fixed files in the initial userdata image are eligible."""
    with image.open("rb") as source:
        reader = Reports(source)
        directory = reader.directory(reader.directory(2)["rom"])
        # The linker pads the tiny program with zeroes, stored as ext2 holes.
        game = reader.file(directory["SQ Path.gba"], limit=4096, sparse=True)
        check = reader.file(directory["SQ Hardware Check.sqtest"], limit=32)
    require(len(game) == 4096 and hashlib.sha256(game).hexdigest() == GAME_SHA,
            "expected the original SQ Path test program")
    require(check == b"SQ self-test v1\n", "unexpected SQ Check marker")
    return game, check


def extract(image, folder):
    verify(image)
    game, check = originals(image)
    folder.mkdir()
    gba = folder / "Nintendo - Game Boy Advance"
    gba.mkdir()
    for path, data in ((gba / "SQ Path.gba", game), (folder / "SQ Hardware Check.sqtest", check)):
        with path.open("xb") as stream:
            stream.write(data)
        require(path.read_bytes() == data, "test file readback failed")
        print(hashlib.sha256(data).hexdigest(), path.name)
    publish(folder / "SQ Panels")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("image", type=Path, help="verified SQ Hardware or Universal image")
    cli.add_argument("folder", type=Path, help="new local Roms directory")
    args = cli.parse_args()
    try:
        extract(args.image, args.folder)
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"Could not prepare SQ test files. {error}")
