import streamlit as st

st.set_page_config(page_title="Production Workspace", layout="wide")
st.title("Film Production Workspace")

tabs = st.tabs(
    [
        "Story development",
        "Screenplay",
        "Direction",
        "Cinematography",
        "Storyboards",
        "Production",
        "Sound and music",
        "Editing and VFX",
        "Continuity",
    ]
)

with tabs[0]:
    st.subheader("Story development")
    st.text_area("Approved logline", height=100)
    st.text_area("Beat sheet", height=220)
    st.warning(
        "No plot or ending changes are approved until the user reviews and explicitly "
        "accepts them."
    )

with tabs[1]:
    st.subheader("Screenplay")
    st.text_input("Scene heading")
    st.text_area("Action")
    character = st.text_input("Character")
    st.text_area(f"Dialogue — {character or 'Character'}")

with tabs[2]:
    st.subheader("Scene direction")
    st.text_area("Scene objective")
    st.text_area("Actor performance beats")

with tabs[3]:
    st.subheading("Cinematography") if hasattr(st, "subheading") else st.subheader(
        "Cinematography"
    )
    st.text_area("Shot breakdown")
    st.caption("Every camera movement must state its storytelling purpose.")

with tabs[4]:
    st.subheader("Storyboard frame")
    st.text_area(
        "Black-and-white graphite pencil storyboard description",
        "Black-and-white graphite pencil sketch, medium shot, cinematic composition...",
    )
    st.text_area("Image prompt")

with tabs[5]:
    st.subheader("Production planning")
    st.text_area("Crew, cast, locations, props, costumes and schedule")

with tabs[6]:
    st.subheader("Sound design and music")
    st.text_area("Ambience, Foley, sound effects and music cues")

with tabs[7]:
    st.subheader("Editing and VFX")
    st.text_area("Edit rhythm, transitions, VFX shots and delivery notes")

with tabs[8]:
    st.subheader("Continuity audit")
    st.text_area("Costume, prop, location, makeup and time continuity log")
