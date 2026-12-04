
import streamlit as st
import pandas as pd

from datasets import load_data
from data_management import render as edit_dataset
from validation import teaching_errors

MODULE_INPUTS = {
    "calendar": [
        "Settings", "Academic_Phases",
        "Holidays", "Events"
    ],
    "timetable": [
        "Settings", "Sections",
        "Faculty", "Subjects",
        "Rooms", "Workload_Norms"
    ],
    "seating": [
        "Settings", "Exam_Students",
        "Exam_Rooms", "Exam_Sessions"
    ],
    "roster": [
        "Settings", "Faculty",
        "Exam_Sessions", "Leave",
        "Exam_Students"
    ],
    "workload": [
        "Settings", "Faculty",
        "Workload_Norms"
    ]
}

LABELS = {
    "Settings": "Scheduling Settings",
    "Academic_Phases": "Academic Phases",
    "Holidays": "Holiday List",
    "Events": "Academic Events",
    "Sections": "Class Sections",
    "Faculty": "Faculty Details",
    "Subjects": "Subject Details",
    "Rooms": "Classrooms",
    "Exam_Students": "Student Exam Registrations",
    "Exam_Rooms": "Examination Rooms",
    "Exam_Sessions": "Examination Sessions",
    "Leave": "Faculty Leave Records",
    "Workload_Norms": "Faculty Workload Rules"
}

def render_inputs(module, store, user):

    st.subheader("Step 1 - Input Configuration")
    st.caption(
        "Review or update the information used "
        "to generate your schedule."
    )

    data = load_data()
    names = MODULE_INPUTS[module]

    mode = st.radio(
        "Choose Input Method",
        [
            "Use Existing Data",
            "Edit / Upload Excel"
        ],
        horizontal=True,
        key="input_mode_" + module
    )

    for i in range(0, len(names), 2):
        cols = st.columns(2)
        for col, name in zip(cols, names[i:i+2]):
            col.metric(
                LABELS.get(name, name),
                len(data.get(name, []))
            )

    selected = st.selectbox(
        "Choose Input Dataset",
        names,
        format_func=lambda n: LABELS.get(n, n),
        key="input_dataset_" + module
    )

    if mode == "Edit / Upload Excel":
        st.info(
            "Edit records manually or upload Excel. "
            "Save the dataset before generating."
        )
        edit_dataset(
            user,
            selected_dataset=selected,
            embedded=True
        )
        st.caption(
            "Saved changes affect future schedules only."
        )
        return False, data

    with st.expander("Preview Input Records", expanded=True):
        frame = pd.DataFrame(data.get(selected, []))
        frame.columns = [
            str(c).replace("_", " ").title()
            for c in frame.columns
        ]
        st.dataframe(
            frame,
            hide_index=True,
            width="stretch"
        )

    st.subheader("Step 2 - Input Readiness")

    errors = []

    optional = {"Holidays", "Events", "Leave"}

    for name in names:
        if not data.get(name) and name not in optional:
            errors.append(
                LABELS.get(name, name) + " is empty."
            )

    if module == "timetable":
        try:
            errors.extend(teaching_errors(data))
        except Exception as exc:
            errors.append(
                "Invalid workload settings: " + str(exc)
            )

    if module == "roster":
        if not store.final("seating").get("summary_rows"):
            errors.append(
                "Publish the examination seating plan first."
            )
        else:
            st.success("Published seating plan available.")

    if module == "workload":
        if not store.final("timetable").get("timetable_long"):
            errors.append(
                "Publish the class timetable first."
            )
        else:
            st.success("Published timetable available.")

        if store.final("roster").get("roster_rows"):
            st.success("Published invigilation roster available.")
        else:
            st.warning(
                "No published roster. Examination duties "
                "will not be included."
            )

    if errors:
        for error in errors:
            st.error(error)
    else:
        st.success("Initial input readiness checks passed.")
        st.caption(
            "Detailed scheduling validation runs "
            "during generation."
        )

    confirmed = st.checkbox(
        "I have reviewed the input data.",
        key="confirm_inputs_" + module
    )

    return confirmed and not errors, data
