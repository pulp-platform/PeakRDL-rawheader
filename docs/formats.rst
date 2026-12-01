Output Formats
==============

PeakRDL-rawheader ships with four built-in output formats, selected with the
:option:`--format` command line option. All of them are rendered from
`Mako <https://www.makotemplates.org/>`_ templates bundled with the plugin, so
their structure can also serve as a starting point for :doc:`custom templates
<templates>`.

The examples below all use the following SystemRDL input:

.. code-block:: systemrdl

    addrmap top {
        enum state {
            IDLE = 0;
            BUSY = 1;
        };

        reg status_reg {
            field {
                encode = state;
            } fld;
        };

        status_reg status[2];
    };


C Header (``c``)
----------------

The default format. Emits base addresses, sizes, offsets, and enum encodings as
C preprocessor ``#define`` macros, wrapped in an include guard derived from the
output file name (``top.h`` becomes ``TOP_H``).

.. code-block:: bash

    peakrdl raw-header top.rdl -o top.h

.. code-block:: c

    #define TOP_STATUS_BASE_ADDR(status_idx) (0x00000000 + (status_idx * 0x00000004))
    #define TOP_STATUS_NUM 0x00000002
    #define TOP_STATUS_STRIDE 0x00000004
    // ...
    #define state__IDLE 0
    #define state__BUSY 1


SystemVerilog Header (``svh``)
------------------------------

The same information as the C header, emitted as SystemVerilog `` `define ``
macros for inclusion in RTL or testbenches.

.. code-block:: bash

    peakrdl raw-header top.rdl -o top.svh --format svh

.. code-block:: systemverilog

    `define TOP_STATUS_BASE_ADDR(status_idx) (64'h0 + (status_idx * 64'h4))
    `define TOP_STATUS_NUM 64'h2
    `define TOP_STATUS_STRIDE 64'h4
    // ...
    `define STATE__IDLE 0
    `define STATE__BUSY 1


SystemVerilog Package (``svpkg``)
---------------------------------

Emits a SystemVerilog package where address calculations are exposed as
``automatic`` functions, enum encodings as ``typedef enum`` types, and the bit
layout of each register type as a ``typedef struct packed``.

.. code-block:: bash

    peakrdl raw-header top.rdl -o top_pkg.sv --format svpkg

.. code-block:: systemverilog

    function automatic longint unsigned TOP_STATUS_BASE_ADDR(input int unsigned status_idx);
        return 64'h0 + (status_idx * 64'h4);
    endfunction
    localparam longint unsigned TOP_STATUS_NUM = 64'h2;
    localparam longint unsigned TOP_STATUS_STRIDE = 64'h4;
    // ...
    typedef enum logic [0:0] {
        IDLE = 1'd0,
        BUSY = 1'd1
    } state_e;

    typedef struct packed {
        logic [30:0] rsvd_31_1; // [31:1]
        state_e      fld;       // [0:0]
    } top__status_reg_t;
    localparam top__status_reg_t TOP__STATUS_REG_RESET = 32'h0;

The register structs give testbenches typed, bit-accurate access to fields:

.. code-block:: systemverilog

    top__status_reg_t r = TOP__STATUS_REG_RESET;
    r.fld = BUSY;
    bus.write(TOP_STATUS_BASE_ADDR(1), r);

Register structs follow these rules:

- One struct is emitted per register *type*, named after its lexical RDL scope
  in the same way as the default ``lexical`` type style of
  `PeakRDL-cheader <https://github.com/SystemRDL/PeakRDL-cheader>`_: a
  register type declared at the root scope keeps its name (``ctrl_reg_t``),
  one declared inside a component is prefixed with that component's type
  (``top__status_reg_t``), and types altered by parameters or dynamic property
  assignments get the unique name the SystemRDL compiler assigns them. If scope
  information is unavailable, the register's hierarchical path is used. Type
  names do not depend on :option:`--base-name` or :option:`--no-prefix`.
- Gaps between fields are filled with ``rsvd_<msb>_<lsb>`` members.
- A field that encodes an enum uses the enum type if both have the same width,
  and a plain ``logic`` vector otherwise.
- The ``<TYPE>_RESET`` constant holds the register's reset value; fields
  without a constant reset value count as ``0``.
- SystemRDL allows a read-only and a write-only field to share bits. A register
  with such overlapping fields gets a struct for each software view,
  ``<TYPE>_r_t`` and ``<TYPE>_w_t``, combined in a ``typedef union packed`` with
  members ``r`` and ``w``. Read-write fields appear in both views, and the reset
  constant only includes readable fields:

  .. code-block:: systemverilog

      typedef struct packed { logic [23:0] rsvd_31_8; logic [7:0] status; } top__io_r_t;
      typedef struct packed { logic [27:0] rsvd_31_4; logic [3:0] cmd;    } top__io_w_t;
      typedef union packed {
          top__io_r_t r;
          top__io_w_t w;
      } top__io_t;

      top__io_t io;
      io.w.cmd = 4'h3;           // to write
      if (io.r.status == 8'h0)   // after reading


Linker Script Header (``ldh``)
------------------------------

Emits a GNU linker script fragment with a ``MEMORY`` region for each memory in
the register map and ``PROVIDE(...)`` symbols for register addresses, strides,
and counts.

.. code-block:: bash

    peakrdl raw-header top.rdl -o top.ldh --format ldh

.. code-block:: text

    /* Memories */
    MEMORY {
      top_array_0 (rw) : ORIGIN = 0x70000000, LENGTH = 0x00100000
      top_imem (rx) : ORIGIN = 0x00000000, LENGTH = 0x00001000
    }

    /* Registers */
    PROVIDE(__top_status_0_base_addr__ = 0x00000000);
    PROVIDE(__top_status_1_base_addr__ = 0x00000004);
    PROVIDE(__top_status_num__ = 0x00000002);
    PROVIDE(__top_status_stride__ = 0x00000004);

Either section can be disabled selectively:

* :option:`--ldh-no-memory`: skip ``MEMORY { ... }`` region emission
* :option:`--ldh-no-symbols`: skip ``PROVIDE(...)`` symbol emission
* :option:`--ldh-no-registers`: skip the register ``PROVIDE(...)`` symbols only,
  keeping the block ones

The attributes of each ``MEMORY`` region are derived from the memory's
SystemRDL properties:

* ``sw`` controls the ``r`` / ``w`` flags
* a user-defined boolean property named ``executable`` controls the ``x`` flag

The ``executable`` property is not part of the SystemRDL standard, so it must be
declared as a user-defined property (UDP) before use:

.. code-block:: systemrdl

    property executable {
      component = mem;
      type = boolean;
    };
