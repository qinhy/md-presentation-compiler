---
title: Binary search
aspect_ratio: "16:9"
---
# Binary search {#title}

Can you find 23 in a sorted list of seven numbers in three guesses?

---

## Start in the middle {#first-guess}

```text
Index    0   1   2   3   4   5   6
Value    3   7  11  15  23  31  42
```

The middle value is 15. Since the list is sorted, every value to its left is also too small.

---

## Three guesses find 23 {#trace}

| Indices left to check | Middle index | Value | Next step |
| --- | --- | --- | --- |
| 0 through 6 | 3 | 15 | Keep 4 through 6 |
| 4 through 6 | 5 | 31 | Keep only 4 |
| 4 only | 4 | 23 | Return index 4 |

---

## Search a sorted list in Python {#implementation}

```python
def search(values, target):
    low, high = 0, len(values) - 1
    while low <= high:
        mid = (low + high) // 2
        if values[mid] == target:
            return mid
        if values[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return None
```

---

## What if we search for 24? {#missing}

1. At index 3, 15 is too small. Move low to 4.
2. At index 5, 31 is too large. Move high to 4.
3. At index 4, 23 is too small. Move low to 5.

Now low exceeds high. The search returns None because no indices remain.
