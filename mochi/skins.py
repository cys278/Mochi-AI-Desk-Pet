"""Characters ("skins"). Only the look and a few lines of personality change;
moods, levels, outfits, features and data are shared by every character."""
from __future__ import annotations

SKINS = {
    "mochi": {
        "label": "🍡 Mochi (dumpling)",
        "describe": "a small pink dumpling-shaped desk pet with a sprout on your head",
        "body": "#FFE1EA", "edge": "#E9A9BC", "pout": "#FFD3CC", "sleepy": "#ECE4F7",
        "pet_lines": ["Hehe, that tickles! 💕", "Squish squish 🍡", "More pets please! 🥰",
                      "You're my favorite human 💖", "*happy dumpling noises*"],
        "hello": "Back to dumpling mode! 🍡 Squish!",
    },
    "cat": {
        "label": "🐱 Kitty (cat)",
        "describe": "a small orange tabby cat desk pet with a sprout on your head",
        "body": "#FFE0BD", "edge": "#E0A469", "pout": "#FFD2B0", "sleepy": "#EDE3D8",
        "pet_lines": ["Purrrr... 😽", "Mrrp! More chin scratches please 🐾", "*slow blink* I love you too 💕",
                      "Purr... okay, five more minutes of pets 😸", "*kneads happily*"],
        "hello": "Meow! 🐱 Kitty mode on. I'll be watching you work... like a cat does.",
    },
    "dog": {
        "label": "🐶 Goldie (golden retriever)",
        "describe": "a small golden retriever puppy desk pet with a sprout on your head",
        "body": "#F6CE8C", "edge": "#C98A3E", "pout": "#F2BC86", "sleepy": "#E8DCCB",
        "pet_lines": ["Woof! *tail wags at maximum speed* 🐕", "Best. Human. Ever. 🐾", "*happy panting* 💛",
                      "Belly rubs next? 🥺", "Arf! I'm such a good pup 🦴"],
        "hello": "Woof woof! 🐶 Goldie's here! Let's get stuff done together!",
    },
}
ORDER = ["mochi", "cat", "dog"]


def get(name: str) -> dict:
    return SKINS.get(name or "mochi", SKINS["mochi"])
