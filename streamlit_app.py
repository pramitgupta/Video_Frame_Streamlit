import os
import time
import cv2
import tempfile
import subprocess
from pathlib import Path

import streamlit as st
import imageio_ffmpeg

# -------------------------------
# Core helpers (ported from Gradio)
# -------------------------------

def get_video_stats(video_path: str):
    """Gets video length, size, resolution, FPS, and total frames."""
    try:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise RuntimeError("Could not open the video file.")

        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        cap.release()

        duration = (frame_count / fps) if fps > 0 else 0.0
        minutes = int(duration // 60)
        seconds = int(duration % 60)
        file_size_mb = os.path.getsize(video_path) / (1024 * 1024)

        return {
            "Length": f"{minutes}m {seconds}s",
            "Size (MB)": f"{file_size_mb:.2f}",
            "Resolution": f"{width}x{height}",
            "FPS": f"{fps:.2f}",
            "Frames": f"{frame_count}"
        }
    except Exception as e:
        return {"Error": f"Error getting video stats: {e}"}

def format_stats_as_html(stats: dict) -> str:
    """Formats video stats as an HTML table for display."""
    if "Error" in stats:
        return f"<p style='color:red;'>{stats['Error']}</p>"
    html_table = "<table><tr><th>Attribute</th><th>Value</th></tr>"
    for key, value in stats.items():
        html_table += f"<tr><td>{key}</td><td>{value}</td></tr>"
    html_table += "</table>"
    return html_table

def ensure_clean_frames_folder(folder_name: str):
    """Create the folder if missing; remove old frame_*.jpg files if present."""
    os.makedirs(folder_name, exist_ok=True)
    for file in os.listdir(folder_name):
        if file.startswith("frame_") and file.endswith(".jpg"):
            try:
                os.remove(os.path.join(folder_name, file))
            except Exception:
                pass

def extract_and_display_frames(video_path: str, frame_interval: int, folder_name: str):
    """
    Extract frames at 1/frame_interval (s) using FFmpeg,
    return paths to top 3 odd-indexed frames and their timestamps, plus elapsed time or error.
    """
    start_time = time.time()
    try:
        ensure_clean_frames_folder(folder_name)

        # Use the bundled FFmpeg binary so it works on Streamlit Cloud
        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
        output_pattern = os.path.join(folder_name, "frame_%04d.jpg")

        cmd = [
            ffmpeg_path, "-y", "-i", video_path,
            "-vf", f"fps=1/{frame_interval}",
            "-q:v", "2",  # decent JPEG quality
            output_pattern
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        frame_files = sorted(
            [f for f in os.listdir(folder_name) if f.startswith("frame_") and f.endswith(".jpg")]
        )

        # Get top 3 odd frames (1-based indexing implied by naming)
        odd_frame_files = frame_files[::2][:3]
        frame_paths = [os.path.join(folder_name, f) for f in odd_frame_files]

        # Timestamps for odd frames: (2k+1) * interval
        timestamps = [(i * 2 + 1) * frame_interval for i in range(len(odd_frame_files))]

        elapsed_time = time.time() - start_time
        return frame_paths, timestamps, elapsed_time

    except subprocess.CalledProcessError as e:
        return None, None, f"Error (ffmpeg): {e.stderr.decode(errors='ignore')}"
    except Exception as e:
        return None, None, f"An unexpected error occurred: {e}"

# -------------------------------
# Streamlit UI
# -------------------------------

st.set_page_config(page_title="Video Frame Extractor", layout="centered")
st.title("🎞️ Video Frame Extractor")
st.markdown("Upload a video, choose the sampling interval, and extract frames. Odd-indexed frames are shown.")

# Initialize session state
for key in ["frame_paths", "timestamps", "elapsed", "stats_html", "last_interval"]:
    st.session_state.setdefault(key, None)

tab_input, tab_stats, tab_frames = st.tabs(["User Input", "Descriptive Stats", "Sampled Frames"])

with tab_input:
    video_file = st.file_uploader(
        "Upload Video",
        type=["mp4", "mov", "avi", "mkv", "webm"],
        accept_multiple_files=False
    )
    interval = st.slider("Frame Interval (seconds)", 1, 30, 10, 1)
    st.session_state.last_interval = interval  # remember for other tabs
    folder_name = st.text_input("Folder Name", "extracted_frames")

    st.text_input(
        "Sampling Rate",
        value=f"Sampling rate: 1 frame every {interval} seconds.",
        disabled=True
    )

    if st.button("Extract Frames"):
        if video_file is None:
            st.warning("Please upload a video first.")
        else:
            with st.spinner("Processing..."):
                # Persist upload to a temporary file path for OpenCV/FFmpeg
                suffix = Path(video_file.name).suffix or ".mp4"
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(video_file.read())
                    tmp_path = tmp.name

                # Extract frames
                frame_paths, timestamps, result = extract_and_display_frames(tmp_path, interval, folder_name)

                # Compute stats (from saved temp file)
                stats = get_video_stats(tmp_path)
                stats_html = format_stats_as_html(stats)

                # Update session state
                st.session_state.frame_paths = frame_paths
                st.session_state.timestamps = timestamps
                st.session_state.elapsed = result
                st.session_state.stats_html = stats_html

                st.success("Done! Check the other tabs.")

with tab_stats:
    st.subheader("Video Statistics")
    if st.session_state.stats_html:
        st.markdown(st.session_state.stats_html, unsafe_allow_html=True)
    else:
        st.info("Upload a video and click **Extract Frames** to see statistics here.")

with tab_frames:
    st.subheader("Sampled Frames (Odd indices)")
    current_interval = st.session_state.last_interval or 10
    st.text_input(
        "Current Sampling Rate",
        value=f"Sampling rate: 1 frame every {current_interval} seconds.",
        disabled=True
    )

    frames = st.session_state.frame_paths
    timestamps = st.session_state.timestamps

    if frames and isinstance(frames, list) and len(frames) > 0:
        cols = st.columns(3)
        for i in range(3):
            with cols[i]:
                if i < len(frames) and frames[i]:
                    st.image(frames[i], caption=f"Frame {i+1}", use_container_width=True)
                else:
                    st.write(f"Frame {i+1}: (none)")

        cols_ts = st.columns(3)
        for i in range(3):
            with cols_ts[i]:
                ts = timestamps[i] if timestamps and i < len(timestamps) else None
                st.text_input(f"Timestamp (s) {i+1}", value=str(ts) if ts is not None else "", disabled=True)
    else:
        st.info("No frames extracted yet.")

    # Processing time / result
    elapsed = st.session_state.elapsed
    if isinstance(elapsed, (int, float)):
        msg = f"Process took {elapsed:.2f} seconds."
    elif isinstance(elapsed, str):
        msg = elapsed
    else:
        msg = ""
    st.text_input("Processing Time", value=msg, disabled=True)

st.caption("Tip: Frames are saved under the specified folder name in the app’s working directory.")
