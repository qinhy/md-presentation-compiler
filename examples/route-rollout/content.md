---
title: Route optimization rollout
author: Network Planning
aspect_ratio: "16:9"
---
# Route optimization rollout {#cover}

First-half review for the operations steering committee

```notes
Welcome everyone. This review covers the first six months of the route optimizer.
We will finish with one decision: whether to fund phase two.
All figures in this deck are fictional sample data.
```

---

## Agenda {#agenda}

1. Results from the first half
2. How the optimizer plans a day
3. Feedback from the depots
4. Next steps and the decision we need

```notes
Keep this short. Mention that the decision is on the last content slide.
```

---

## Results {#part-results}

What changed between January and June

---

## Four numbers for the half year {#headline}

| Measure | Result |
| --- | --- |
| On-time delivery | 96.4% |
| Fuel per route | −11% |
| Planner hours saved weekly | 38 |
| Routes optimized | 12,480 |

```notes
On-time delivery is the June figure across all twelve live depots.
Planner hours are summed across depots, per week.
```

---

## On-time delivery rose every month {#on-time}

| Month | 2025 | 2026 |
| --- | --- | --- |
| Jan | 89.1% | 92.8% |
| Feb | 88.4% | 94.0% |
| Mar | 90.2% | 95.1% |
| Apr | 89.7% | 96.3% |
| May | 90.5% | 97.2% |
| Jun | 91.0% | 97.6% |

The live depots passed the 95% target in March, and the gap to last year widened every month.

```notes
Point out that 2025 stayed flat near 90%, so the gain is not seasonal.
```

---

## Savings grew as depots joined {#savings}

| Quarter | Net savings ($k) |
| --- | --- |
| Q3 2025 | 42 |
| Q4 2025 | 118 |
| Q1 2026 | 236 |
| Q2 2026 | 391 |

- Three pilot depots joined in Q3 2025.
- Nine more depots joined in Q1 2026.
- Savings are net of the annual licence.

```notes
Savings combine fuel and overtime. The four quarters total $787k.
```

---

## Every region improved {#regions}

| Region | Depots | On-time before | On-time after | Fuel per route |
| --- | --- | --- | --- | --- |
| Kanto | 4 | 90.3% | 96.8% | −12% |
| Kansai | 3 | 89.5% | 96.9% | −13% |
| Chubu | 2 | 91.2% | 96.1% | −9% |
| Kyushu | 2 | 88.7% | 95.4% | −10% |
| Tohoku | 1 | 87.9% | 94.6% | −8% |

```notes
Tohoku is still below the 95% target. Its single depot joined in May and has had one full month.
```

---

## How it works {#part-how}

From order cutoff to the driver's handheld

---

## Planning a day, before and after {#compare}

### Before {#before}

- Planners built routes by hand each evening.
- Late orders waited for the following day.
- Drivers re-ordered stops on the road.

### After {#after}

- The optimizer publishes all routes at 21:00.
- Orders received by 20:00 join the next run.
- Drivers follow one sequence on the handheld.

```notes
Planners now review a draft instead of building one. That is where the 38 hours come from.
```

---

## Loops replace crossing routes {#map}

![Three optimized delivery loops around one depot, drawn over the crossing legacy routes](assets/route-map.png)

Colored loops show the optimized routes for one Kansai depot. Grey lines show the same stops in the legacy order.

Average distance per route fell from 148 km to 131 km.

```notes
This is a real day's stop list from the pilot, redrawn. Each colour is one vehicle.
```

---

## One rule file drives each depot {#config}

```yaml
depot: kobe-02
order_cutoff: "20:00"
publish_at: "21:00"
vehicles:
  max_stops: 42
  max_hours: 9.5
objective:
  minimize: [distance, overtime]
  keep_time_windows: true
```

- Planners edit rules, not routes.
- Each change is reviewed before release.
- Every run stores its inputs for audit.

```notes
Depot leads own their rule file. Network Planning reviews changes twice a week.
```

---

## Feedback from the depots {#part-voices}

What supervisors and drivers told us

---

## A supervisor's view {#voice}

> “I used to spend the last hour of every shift rebuilding tomorrow’s routes. Now I review the draft, fix two or three stops and go home.”
>
> — Depot supervisor, Kobe

```notes
Twenty-three of the twenty-six supervisors we surveyed asked to keep the optimizer.
```

---

## 大阪拠点からの声 {#osaka}

> 「積み込み順がルート順と一致したので、出発が平均20分早くなりました。」
>
> — 大阪第二センター 配車担当

- 積み込み順の自動出力を全拠点へ展開したい。
- 狭い道路が多い地区では、手動調整を残す。
- 新人ドライバーの研修期間が短くなった。

```notes
The Osaka team asked us to share their feedback in their own words.
Their loading-order request is part of the August milestone.
```

---

## Next steps {#part-next}

Rollout, risks and the decision

---

## Rollout plan for the second half {#timeline}

### July {#jul}

Add six depots in Shikoku and Hokuriku.

### August {#aug}

Connect the optimizer to the loading plan.

### September {#sep}

Re-plan late orders during the day.

### Q4 {#q4}

Reach all 24 depots and retire manual planning.

```notes
Each step depends on the previous one. September is the riskiest because it changes driver routines mid-shift.
```

---

## Risks we are managing {#risks}

| Risk | Likelihood | Mitigation |
| --- | --- | --- |
| Map data misses new roads | Medium | Weekly map refresh and driver reports |
| Planners override too often | Low | Review overrides every Friday |
| Handheld coverage gaps | Medium | Offline route cache on every device |
| Peak season volume | High | Two optimizer runs per night in December |

---

## Approve phase two {#decision}

Phase two costs ¥48M and reaches all 24 depots by December.

1. Approve the ¥48M budget for July to December.
2. Name one depot lead for each new region.
3. Review results at the January steering meeting.

```notes
Ask for a decision on item one today. Items two and three can follow by email.
```

---

# Thank you {#close}

Questions and discussion

network-planning@kestrel.example
