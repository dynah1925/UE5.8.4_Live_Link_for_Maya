"""UE 5.8.4 Live Link for Maya / dynah1925. Run from Unreal's Execute Python Script menu."""

import builtins
import importlib.util
import os
from pathlib import Path
import time

import unreal as u


def load_bridge():
    spec = importlib.util.spec_from_file_location(
        "gemview_bridge", Path(__file__).with_name("bridge.py")
    )
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    return api


def pose(p, r):
    return [p.x, p.y, p.z, r.pitch, r.yaw, r.roll]


def unpack(v):
    return u.Vector(*v[:3]), u.Rotator(pitch=v[3], yaw=v[4], roll=v[5])


def actor_pose(a):
    return pose(a.get_actor_location(), a.get_actor_rotation())


def move_prop(a, v):
    a.set_actor_location_and_rotation(*unpack(v), False, True)


class Receiver:
    def __init__(self):
        if "-run=" in u.SystemLibrary.get_command_line().lower():
            raise RuntimeError("Run in the interactive Unreal Editor, outside commandlets.")
        self.api = load_bridge()
        self.cfg = self.api.profile()
        self.digest = self.api.signature(self.cfg)
        self.le = u.get_editor_subsystem(u.LevelEditorSubsystem)
        self.editor = u.get_editor_subsystem(u.UnrealEditorSubsystem)
        self.world = self.editor.get_editor_world()
        if not self.world or self.editor.get_game_world():
            raise RuntimeError("Open an editor level outside PIE.")
        self.owner = None
        self.failed = None
        self.props = []
        self.cam = self.seq = self.handle = None
        self.last = self.next = 0
        self.pid = os.getpid()
        self.channel = self.api.wire.Channel(self.pid, True)
        self.handle = u.register_slate_post_tick_callback(self.tick)
        u.log(f"UE 5.8.4 Live Link for Maya ready | PID {self.pid} | {self.world.get_name()}")

    def start_props(self):
        table = {row["actor"]: [] for row in self.cfg["props"]}
        # Include transient preview actors omitted by EditorActorSubsystem.
        for actor in u.GameplayStatics.get_all_actors_of_class(self.world, u.Actor):
            label = actor.get_actor_label()
            if label in table:
                table[label].append(actor)
        rows = []
        for label, matches in table.items():
            if len(matches) != 1:
                raise ValueError("Prop missing or ambiguous: " + label)
            a = matches[0]
            root = a.get_editor_property("root_component")
            if (
                not root
                or root.get_editor_property("mobility") != u.ComponentMobility.MOVABLE
                or a.get_attach_parent_actor()
            ):
                raise ValueError("Requires detached Movable actor: " + label)
            rows.append([a, actor_pose(a), None])
        self.props = rows

    def props_update(self, poses):
        if not poses:
            self.restore_props()
            return
        if not self.props:
            self.start_props()
        for a, _, last in self.props:
            if not u.SystemLibrary.is_valid(a) or (last and not self.api.near(actor_pose(a), last)):
                raise ValueError("Prop changed in UE. Stop and check actor bindings.")
        for row, v in zip(self.props, poses):
            a, _, last = row
            if last != v:
                move_prop(a, v)
                row[2] = v

    def restore_props(self):
        old, self.props = self.props, []
        for a, initial, last in old:
            try:
                if last and u.SystemLibrary.is_valid(a) and self.api.near(actor_pose(a), last):
                    move_prop(a, initial)
            except Exception as exc:
                u.log_warning("UE 5.8.4 Live Link for Maya restore: " + str(exc))

    def read_cam(self, key):
        return pose(*self.le.get_level_viewport_camera_info(key)) + [
            self.le.get_level_viewport_fov(key)
        ]

    def move_cam(self, key, value):
        self.le.set_level_viewport_camera_info(*unpack(value), key)
        if abs(self.le.get_level_viewport_fov(key) - value[-1]) > 0.0001:
            self.le.set_level_viewport_fov(value[-1], key)
        self.le.editor_invalidate_viewports()

    def locked(self, key):
        seq = u.LevelSequenceEditorBlueprintLibrary
        return self.le.get_pilot_level_actor(key) or (
            seq.get_current_level_sequence()
            and self.le.get_allows_cinematic_control(key)
            and seq.is_camera_cut_locked_to_viewport()
        )

    def restore_cam(self):
        old, self.cam = self.cam, None
        if old:
            key, initial, last = old
            if (
                key in self.le.get_viewport_config_keys()
                and not self.locked(key)
                and self.api.near(self.read_cam(key), last)
            ):
                self.move_cam(key, initial)

    def camera_update(self, pkt, keys):
        if not pkt.get("camera"):
            self.restore_cam()
            return "off"
        if len(keys) not in (1, 2) or pkt["slot"] >= len(keys):
            self.restore_cam()
            return "check layout"
        k = keys[pkt["slot"]]
        if self.cam and self.cam[0] != k:
            self.restore_cam()
        if self.locked(k):
            self.restore_cam()
            return "piloted or cut"
        goal = pkt["camera"]
        current = self.read_cam(k)
        if self.cam is None:
            self.cam = [k, current, current]
        if not self.api.near(current, goal):
            self.move_cam(k, goal)
        self.cam[2] = goal
        return "sync"

    def sequence_update(self, pkt):
        lib = u.LevelSequenceEditorBlueprintLibrary
        seq = lib.get_current_level_sequence()
        if not seq or lib.is_playing() or not pkt.get("sequence"):
            self.restore_time()
            return "off" if not pkt.get("sequence") else "open a paused sequence"
        unit = u.MovieSceneTimeUnit.TICK_RESOLUTION
        at = lib.get_global_position(unit)
        if not self.seq or self.seq[0] != seq:
            self.seq = [seq, lib.get_global_position(unit), None]
        value = self.api.tick_at(pkt["frame"], pkt["fps"], seq.get_tick_resolution())
        if at.frame.frame_number.value != value:
            at.frame = u.FrameTime(frame_number=u.FrameNumber(value=value))
            lib.set_global_position(at, unit)
        self.seq[2] = value
        return "sync"

    def restore_time(self):
        previous, self.seq = self.seq, None
        if previous:
            lib = u.LevelSequenceEditorBlueprintLibrary
            unit = u.MovieSceneTimeUnit.TICK_RESOLUTION
            if (
                previous[0] == lib.get_current_level_sequence()
                and not lib.is_playing()
                and lib.get_global_position(unit).frame.frame_number.value == previous[2]
            ):
                lib.set_global_position(previous[1], unit)

    def subject_status(self):
        if not self.cfg["subjects"]:
            return {}
        lib = u.LiveLinkBlueprintLibrary
        keys = lib.get_live_link_subjects(False, False)
        active = {
            str(k.subject_name.name): lib.get_live_link_subject_state(k.subject_name) for k in keys
        }
        return {
            s["subject"]: "ready"
            if active.get(s["subject"]) == u.LiveLinkSubjectState.CONNECTED
            else "waiting"
            for s in self.cfg["subjects"]
        }

    def release(self):
        self.owner = None
        for fn in (self.restore_cam, self.restore_props, self.restore_time):
            try:
                fn()
            except Exception as exc:
                u.log_warning("UE 5.8.4 Live Link for Maya restore: " + str(exc))

    def tick(self, delta):
        now = time.monotonic()
        if now < self.next:
            return
        self.next = now + 0.008
        reply = dict(version=self.api.VERSION, pid=self.pid, profile=self.digest, status="waiting")
        session = None
        try:
            if self.editor.get_editor_world() != self.world:
                self.stop()
                return
            if self.editor.get_game_world() or self.le.is_in_play_in_editor():
                self.release()
                self.channel.send(dict(reply, status="Exit PIE"))
                return
            pkt = self.channel.read(age=1.5)
            keys = sorted(self.le.get_viewport_config_keys(), key=str)
            # The standard maximized perspective still owns three hidden orthographic panes.
            if len(keys) > 2:
                active = self.le.get_active_viewport_config_key()
                keys = [active] if active in keys else []
            reply.update(level=self.world.get_name(), panes=len(keys))
            if not pkt:
                if self.owner:
                    self.release()
                self.next = now + 0.15
            elif pkt.get("session") and pkt.get("session") == self.owner and pkt.get("stop"):
                self.release()
            elif pkt.get("session") and not pkt.get("stop"):
                session = pkt["session"]
                if self.failed and self.failed[0] == session:
                    self.channel.send(dict(reply, status=self.failed[1]))
                    return
                if self.owner and session != self.owner:
                    if now - self.last < 1.5:
                        self.channel.send(
                            dict(reply, status="Another Maya is connected", session=self.owner)
                        )
                        return
                    self.release()
                self.api.validate(pkt, self.cfg)
                self.owner, self.last = session, now
                self.props_update(pkt.get("props", []))
                reply.update(
                    status="connected",
                    camera=self.camera_update(pkt, keys),
                    timeline=self.sequence_update(pkt),
                    subjects=self.subject_status(),
                    props=len(self.props),
                    frame=pkt.get("frame"),
                )
        except Exception as exc:
            self.release()
            reply.update(status="Error: " + str(exc)[:200])
            if session:
                self.failed = (session, reply["status"])
        self.channel.send(dict(reply, session=self.owner))

    def stop(self):
        if self.handle is not None:
            u.unregister_slate_post_tick_callback(self.handle)
            self.handle = None
            self.release()
            self.channel.close()
            u.log("UE 5.8.4 Live Link for Maya stopped")


if __name__ != "gemview_tests":
    old = getattr(builtins, "_gemview_receiver", None)
    if old:
        old.stop()
    builtins._gemview_receiver = Receiver()
