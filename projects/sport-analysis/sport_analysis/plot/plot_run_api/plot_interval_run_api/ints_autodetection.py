import pandas as pd
from garmin_connect_client import ActivityDetailsResponse

### TODO SEE ALSO THE DIR 'autodetect_intervals' that I moved to the Desktop.

### TODO this code works only with garmin_activity_id=24806546920
### Avevo impostato un Garmin workout ed ho scelto "Track Run",
###  ma poi abbiamo corso su strada e l'algoritmo che calcola le distanze
###  si e sballato. Quindi ho dovuto estrarre gli intervalli con autodetection.


def autodetect_intervals(
    garmin_details_resp: ActivityDetailsResponse,
    # 15 Secondi minimi perché un intervallo sia considerato "reale"
    min_duration_threshold=15,
) -> tuple[dict, float]:
    intervals_data: list[dict] = []

    df = pd.DataFrame(
        {
            "elapsed_time": garmin_details_resp.get_elapsed_time_stream(),
            "speed": garmin_details_resp.get_speed_stream(do_remove_none_values=False),
            "distance": garmin_details_resp.get_distance_stream(),
            "hr": garmin_details_resp.get_heartrate_stream(do_remove_none_values=False),
        }
    )
    del garmin_details_resp

    speed_threshold = df["speed"].median() * 1.05
    df["MA(speed)"] = df["speed"].rolling(window=3, center=True, min_periods=1).mean()
    df["is_fast"] = df["MA(speed)"] > speed_threshold

    # --- INIZIO PASSO 2: DEBOUNCING ---
    # Raggruppiamo i blocchi contigui di True/False
    # (il trucco del .shift() e .cumsum() crea un ID univoco per ogni blocco contiguo)
    df["block_id"] = (df["is_fast"] != df["is_fast"].shift(1)).cumsum()

    # Calcoliamo quanti secondi dura ogni blocco.
    # Poiché ogni riga di solito rappresenta circa 1 secondo, contiamo le righe.
    # In alternativa si può calcolare l'elapsed_time esatto.
    block_lengths = df.groupby("block_id").size()

    for block_id, length in block_lengths.items():
        if length < min_duration_threshold and block_id > 1:
            # Trova gli indici di questo micro-blocco
            block_indices = df[df["block_id"] == block_id].index

            # Assegna il valore di 'is_fast' del record precedente (se esiste)
            if block_indices[0] > 0:
                preceding_value = df.loc[block_indices[0] - 1, "is_fast"]
                df.loc[block_indices, "is_fast"] = preceding_value

            ## Vecchio codice che non funziona in qs caso:
            #    a 16 sec dalla fine dell'intervallo veloce ci sono 5 sec sotto
            #    la speed threshold e poi 11 sec sopra. Se min_duration_threshold è
            #    15 secondi allora i primi 5 sec diventano fast e gli altri 11 slow,
            #    che è un errore.
            # # Inverti lo stato: se era un falso 'veloce' (True) in mezzo a un lento, diventa False.
            # # Se era un falso 'lento' in mezzo a un veloce, diventa True.
            # df.loc[block_indices, "is_fast"] = ~df.loc[block_indices, "is_fast"]
    # --- FINE PASSO 2 ---

    # Identify the actual intervals.
    # fast_interval_duration = 60  # Seconds.
    # slow_interval_duration = 60  # Seconds.
    # interval_duration_tolerance = 8  # Seconds.
    fast_int_distances = [1000, 1500, 2000]  # Meters.
    slow_int_duration = 5 * 60  # Seconds.
    fast_int_distance_tolerance = 200  # Meters.
    slow_int_duration_tolerance = 5 * 60  # Seconds.
    # n_expected_interval_couples = 16
    curr_start_ix = 0
    curr_end_ix = None
    curr_is_fast = df["is_fast"].iloc[0]
    was_prev_int_valid = False

    for i in range(1, len(df)):
        # # Check if we have already collected the right n of intervals.
        # if len(intervals_data) >= n_expected_interval_couples * 2:
        #     break

        # If it's an interval change (fast interval to slow or viceversa)
        #  or if it's the end of the array.
        if df["is_fast"].iloc[i] != curr_is_fast or i == len(df) - 1:
            # Found the end of the interval that started at `curr_start_ix`.
            curr_end_ix = i - 1

            # Special case: the end of the dataframe.
            if i == len(df) - 1:
                curr_end_ix = i

            # # Ensure the found interval has the right duration.
            elapsed_duration = (
                df["elapsed_time"].iloc[curr_end_ix]
                - df["elapsed_time"].iloc[curr_start_ix]
            )
            # if (
            #     curr_is_fast
            #     and abs(elapsed_duration - fast_interval_duration)
            #     <= interval_duration_tolerance
            # ) or (
            #     not curr_is_fast
            #     and abs(elapsed_duration - slow_interval_duration)
            #     <= interval_duration_tolerance
            # ):
            #     speed_avg = df["speed"].iloc[curr_start_ix : curr_end_ix + 1].mean()
            #     interval_data = IntervalData(
            #         stream_start_index=curr_start_ix,
            #         stream_end_index=curr_end_ix,
            #         is_fast=curr_is_fast,
            #         elapsed_duration=elapsed_duration,
            #         speed_avg=speed_avg,
            #     )
            #     intervals_data.append(interval_data)

            # Ensure the found interval has the right duration.
            distance = (
                df["distance"].iloc[curr_end_ix] - df["distance"].iloc[curr_start_ix]
            )
            is_valid = False
            if curr_is_fast:
                for fast_interval_distance in fast_int_distances:
                    if (
                        abs(distance - fast_interval_distance)
                        <= fast_int_distance_tolerance
                    ):
                        is_valid = True
                        break
            else:  # is slow:
                if was_prev_int_valid:
                    if (
                        abs(elapsed_duration - slow_int_duration)
                        <= slow_int_duration_tolerance
                    ):
                        is_valid = True

            if is_valid:
                speed_avg = df["speed"].iloc[curr_start_ix : curr_end_ix + 1].mean()
                hr_slice = df["hr"].iloc[curr_start_ix : curr_end_ix + 1]

                intervals_data.append(
                    dict(
                        stream_start_ix=curr_start_ix,
                        stream_end_ix=curr_end_ix,
                        group_id=0 if curr_is_fast else 1,
                        type_original=None,
                        elapsed_duration=elapsed_duration,
                        speed_avg=speed_avg,
                        # speed_drop
                        hr_avg=hr_slice.mean().round(),
                        hr_max=hr_slice.max(),
                        hr_min=hr_slice.min(),
                        # hr_drop
                        distance=distance,
                        start_ts=None,
                        end_ts=None,
                    )
                )

            # Update the counters.
            curr_start_ix = i
            curr_is_fast = df["is_fast"].iloc[i]
            was_prev_int_valid = is_valid

    return intervals_data, speed_threshold
