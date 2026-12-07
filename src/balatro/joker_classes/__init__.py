"""Joker behavior classes, one module per family. Each class is registered with @register_joker;
jokers.py imports every module at its end, which registers them.

flat_jokers          flat bonuses and the passive rule jokers (hand size, Splash, Smeared, ...)
hand_type_jokers     bonuses for the hand type played
per_card_jokers      per scoring card (suit, rank, face) and held-in-hand bonuses
round_end_jokers     discard and round-end money, sell value, retriggers
scaling_jokers       copiers and scaling state (Ride the Bus, Obelisk, ...), Mr. Bones, Invisible
destruction_jokers   destroy and create (Madness, Riff-Raff, Sixth Sense, ...)
random_jokers        chance rolls (the seeded roll helpers) and random card changes
special_jokers       boss disabling, sale and shop-leave effects, one-offs (Chicot, Perkeo, ...)
common               suit and rank helpers shared by the modules above
"""
