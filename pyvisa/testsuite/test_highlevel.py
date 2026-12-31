# -*- coding: utf-8 -*-
"""Test highlevel functions not requiring an actual backend."""

import gc
import logging
import os
import sys
from importlib import import_module
from weakref import WeakValueDictionary, ref

import pytest

from pyvisa import ResourceManager, constants, errors, highlevel, resources, rname
from pyvisa.ctwrapper import IVIVisaLibrary

from . import BaseTestCase


@pytest.fixture
def load_fake_extensions():
    """Temporarily load the extensions into the path."""
    path = os.path.join(os.path.dirname(__file__), "fake-extensions")
    sys.path.append(path)
    try:
        yield
    finally:
        sys.path.remove(path)


class TestHighlevel(BaseTestCase):
    """Test highlevel functionalities."""

    CHECK_NO_WARNING = False

    @pytest.mark.parametrize("library_path", ["", "cache"])
    @pytest.mark.parametrize("collection", ["live", "before", "during"])
    def test_library_cache_collection(self, monkeypatch, library_path, collection):
        class CollectingCache(WeakValueDictionary):
            collect_on_lookup = False

            def __getitem__(self, key):
                if self.collect_on_lookup:
                    gc.collect()
                return super().__getitem__(key)

        class FakeLibrary(highlevel.VisaLibraryBase):
            @staticmethod
            def get_library_paths():
                return ["cache"]

        cache = CollectingCache()
        monkeypatch.setattr(FakeLibrary, "_registry", cache)
        gc_enabled = gc.isenabled()
        gc.disable()
        try:
            original = FakeLibrary("cache")
            # Keep the weakly cached value alive only until cyclic collection.
            setattr(original, "_cache_cycle", original)
            original_ref = ref(original)
            if collection != "live":
                del original
            if collection == "before":
                gc.collect()
            cache.collect_on_lookup = collection == "during"

            library = FakeLibrary(library_path)

            if collection == "live":
                assert library is original
            else:
                assert original_ref() is None
            assert library.library_path == "cache"
            assert FakeLibrary(library_path) is library
        finally:
            if gc_enabled:
                gc.enable()

    @pytest.mark.parametrize(
        "rsc_name, values",
        [
            ("TCPIP::192.168.0.1::INSTR", (constants.InterfaceType.tcpip, 0, "INSTR")),
            ("TCPIP1::192.168.0.1::INSTR", (constants.InterfaceType.tcpip, 1, "INSTR")),
            (
                "TCPIP::192.168.0.1::5000::SOCKET",
                (constants.InterfaceType.tcpip, 0, "SOCKET"),
            ),
            (
                "TCPIP2::192.168.0.1::5000::SOCKET",
                (constants.InterfaceType.tcpip, 2, "SOCKET"),
            ),
            (
                "TCPIP::192.168.0.1::0::SOCKET",
                (constants.InterfaceType.tcpip, 0, "SOCKET"),
            ),
            (
                "TCPIP::192.168.0.1::65535::SOCKET",
                (constants.InterfaceType.tcpip, 0, "SOCKET"),
            ),
            (
                "TCPIP2::192.168.0.1::05025::SOCKET",
                (constants.InterfaceType.tcpip, 2, "SOCKET"),
            ),
            ("GPIB::1::INSTR", (constants.InterfaceType.gpib, 0, "INSTR")),
            ("GPIB::INTFC", (constants.InterfaceType.gpib, 0, "INTFC")),
            ("GPIB2::1::INSTR", (constants.InterfaceType.gpib, 2, "INSTR")),
            ("GPIB3::INTFC", (constants.InterfaceType.gpib, 3, "INTFC")),
            (
                "USB1::0x1111::0x2222::0x4445::0::RAW",
                (constants.InterfaceType.usb, 1, "RAW"),
            ),
            (
                "USB0::0x1112::0x2223::0x1234::0::INSTR",
                (constants.InterfaceType.usb, 0, "INSTR"),
            ),
            ("ASRL2::INSTR", (constants.InterfaceType.asrl, 2, "INSTR")),
            ("ASRL/dev/tty0::INSTR", (constants.InterfaceType.asrl, None, "INSTR")),
        ],
    )
    def test_base_class_parse_resource(self, rsc_name, values):
        """Test the base class implementation of parse_resource."""
        lib = highlevel.VisaLibraryBase("test")
        info, _ret_code = lib.parse_resource(None, rsc_name)

        # interface_type interface_board_number resource_class resource_name alias
        for parsed, value in zip(info, (*values[:2], None, None, None)):
            assert parsed == value

        info, _ret_code = lib.parse_resource_extended(None, rsc_name)
        # interface_type interface_board_number resource_class resource_name alias
        for parsed, value in zip(
            info,
            (*values, rname.to_canonical_name(rsc_name), None),
        ):
            assert parsed == value

    def test_ignore_warning_after_error(self):
        """A failed operation must not suppress warnings on later calls."""
        lib = highlevel.VisaLibraryBase("warning-after-error")
        status = constants.StatusCode.success_max_count_read

        with pytest.raises(errors.VisaIOError):
            with lib.ignore_warning(1, status):
                lib.handle_return_value(1, constants.StatusCode.error_timeout)

        with pytest.warns(errors.VisaIOWarning):
            lib.handle_return_value(1, status)

    def test_ignore_warning_nested(self, recwarn):
        """Leaving an inner context must preserve the outer suppression."""
        lib = highlevel.VisaLibraryBase("nested-warning")
        status = constants.StatusCode.success_max_count_read

        with lib.ignore_warning(1, status):
            with lib.ignore_warning(1, status):
                lib.handle_return_value(1, status)
            lib.handle_return_value(1, status)
            assert not recwarn

        with pytest.warns(errors.VisaIOWarning):
            lib.handle_return_value(1, status)

    def test_base_class_parse_resource_error(self):
        """Test errors in the base class implementation of parse_resource."""
        lib = highlevel.VisaLibraryBase("test")
        rsc_name = "UNKNOWN::1::INSTR"
        info, ret_code = lib.parse_resource(None, rsc_name)

        assert ret_code == constants.StatusCode.error_invalid_resource_name
        assert info[0] == constants.InterfaceType.unknown

    @pytest.mark.parametrize("port", ["notaport", "5000.5", "-1", "65536"])
    def test_base_class_parse_resource_invalid_socket_port(self, port):
        lib = highlevel.VisaLibraryBase("test")
        name = f"TCPIP::127.0.0.1::{port}::SOCKET"
        for parse in (lib.parse_resource, lib.parse_resource_extended):
            info, status = parse(None, name)
            assert status == constants.StatusCode.error_invalid_resource_name
            assert info == highlevel.ResourceInfo(
                constants.InterfaceType.unknown, 0, None, None, None
            )

    @pytest.mark.parametrize("name", ["VICP", "vicp"])
    def test_base_class_parse_resource_bare_vicp(self, name):
        lib = highlevel.VisaLibraryBase("test")
        for parse in (lib.parse_resource, lib.parse_resource_extended):
            info, status = parse(None, name)
            assert status == constants.StatusCode.error_invalid_resource_name
            assert info == highlevel.ResourceInfo(
                constants.InterfaceType.unknown, 0, None, None, None
            )

    def test_specifying_path_open_visa_library(self, caplog):
        """Test handling a specified path in open_visa_library."""
        with caplog.at_level(logging.DEBUG):
            with pytest.raises(Exception):
                highlevel.open_visa_library("non/existent/file")

        assert "Could not open VISA wrapper" in caplog.records[0].message
        assert "non/existent/file" in caplog.records[0].message

    def test_handling_error_in_opening_library(self, caplog):
        """Test handling errors when trying to open a Visa library."""

        class FakeLibrary(highlevel.VisaLibraryBase):
            @classmethod
            def get_library_paths(cls):
                return ["oserror", "error"]

            def _init(self):
                if self.library_path == "oserror":
                    raise OSError("oserror")
                else:
                    raise Exception("error")

        with caplog.at_level(logging.DEBUG):
            with pytest.raises(OSError) as cm:
                FakeLibrary()

        assert "oserror" in caplog.records[0].message

        msg = str(cm.exconly()).split("\n")
        assert len(msg) == 3
        assert "oserror" in msg[1]
        assert "error" in msg[2]

    @pytest.mark.usefixtures("load_fake_extensions")
    def test_list_backends(self):
        """Test listing backends."""
        highlevel._WRAPPERS.clear()
        backends = highlevel.list_backends()

        assert "ivi" in backends
        assert "test" in backends

    @pytest.mark.usefixtures("load_fake_extensions")
    def test_get_wrapper_class(self):
        """Test retrieving a wrapper class."""
        highlevel._WRAPPERS.clear()

        highlevel.get_wrapper_class("ivi")
        assert "ivi" in highlevel._WRAPPERS

        highlevel.get_wrapper_class("test")
        assert "test" in highlevel._WRAPPERS

        with pytest.raises(ValueError):
            highlevel.get_wrapper_class("dummy")

    def test_get_default_wrapper(self, caplog):
        """Test retrieving the default wrapper."""
        old_lib = IVIVisaLibrary.get_library_paths
        old_wrap = highlevel.get_wrapper_class

        def no_visa_found():
            return []

        def visa_found():
            return [""]

        def py_wrapper_class(backend):
            return True

        def no_py_wrapper_class(backend):
            raise ValueError()

        try:
            # No implementation found
            IVIVisaLibrary.get_library_paths = staticmethod(no_visa_found)
            highlevel.get_wrapper_class = no_py_wrapper_class

            with pytest.raises(ValueError) as exc:
                with caplog.at_level(logging.DEBUG):
                    highlevel._get_default_wrapper()

            assert "VISA implementation" in exc.exconly()
            assert "IVI binary" in caplog.records[0].message
            assert "find pyvisa-py" in caplog.records[1].message

            caplog.clear()
            # Pyvisa-py found
            highlevel.get_wrapper_class = py_wrapper_class

            with caplog.at_level(logging.DEBUG):
                assert highlevel._get_default_wrapper() == "py"

            assert "IVI binary" in caplog.records[0].message
            assert "pyvisa-py is available" in caplog.records[1].message

            caplog.clear()
            # IVI visa found
            IVIVisaLibrary.get_library_paths = staticmethod(visa_found)

            with caplog.at_level(logging.DEBUG):
                assert highlevel._get_default_wrapper() == "ivi"

            assert "IVI implementation available" in caplog.records[0].message

        finally:
            IVIVisaLibrary.get_library_paths = old_lib
            highlevel.get_wrapper_class = no_py_wrapper_class = old_wrap

    def test_register_resource_class(self, caplog):
        """Test registering resource classes."""
        old = highlevel.ResourceManager._resource_classes.copy()
        try:

            class SubTCPIP(resources.TCPIPInstrument):
                pass

            with caplog.at_level(logging.WARNING):
                highlevel.ResourceManager.register_resource_class(
                    constants.InterfaceType.tcpip, "INSTR", SubTCPIP
                )

            assert caplog.records

            assert (
                highlevel.ResourceManager._resource_classes[
                    (constants.InterfaceType.tcpip, "INSTR")
                ]
                is SubTCPIP
            )
        finally:
            highlevel.ResourceManager._resource_classes = old

    def test_register_resource_class_missing_attr(self):
        """Test registering resource classes."""
        old = highlevel.ResourceManager._resource_classes.copy()
        try:
            with pytest.raises(TypeError):
                highlevel.ResourceManager.register_resource_class(
                    constants.InterfaceType.tcpip, "INSTR", object
                )
            assert (
                highlevel.ResourceManager._resource_classes[
                    (constants.InterfaceType.tcpip, "INSTR")
                ]
                is not object
            )
        finally:
            highlevel.ResourceManager._resource_classes = old

    def test_base_get_library_paths(self):
        """Test the base class implementation of get_library_paths."""
        assert () == highlevel.VisaLibraryBase.get_library_paths()

    def test_base_get_debug_info(self):
        """Test the base class implementation of get_debug_info."""
        assert len(highlevel.VisaLibraryBase.get_debug_info()) == 1

    @pytest.mark.parametrize("library_prefix", ["", "a", "a@b"])
    @pytest.mark.usefixtures("load_fake_extensions")
    def test_open_resource_attr(self, library_prefix: str):
        """Test handling errors when trying to open a Visa library."""
        highlevel._WRAPPERS.clear()
        pkg = import_module("pyvisa_test_open")
        highlevel.get_wrapper_class("test_open")

        with ResourceManager(f"{library_prefix}@test_open") as rm:
            assert rm is not None
            instr = rm.open_resource("TCPIP::192.168.0.1::INSTR")

        assert isinstance(instr, pkg.FakeResource)
        assert rm.visalib.open_resource_called  # type: ignore[attr-defined]

    @pytest.mark.usefixtures("load_fake_extensions")
    def test_resource_manager_context_manager_closes_session(self):
        """Test session was invalidated on context exit."""
        # Using the test backend provided in the fake extensions to avoid
        # loading a full VISA implementation.
        with ResourceManager("@test_open") as rm:
            assert rm.session is not None
        with pytest.raises(errors.InvalidSession):
            rm.session

    @pytest.mark.usefixtures("load_fake_extensions")
    def test_resource_manager_context_manager_does_not_throw_on_double_close(self):
        """Test that exit from context does not throw if session was already closed."""
        # Using the test backend provided in the fake extensions to avoid
        # loading a full VISA implementation.
        with ResourceManager("@test_open") as rm:
            assert rm.session is not None
            rm.close()
