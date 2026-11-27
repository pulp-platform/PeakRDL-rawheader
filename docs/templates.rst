Custom Templates
================

The built-in formats are rendered from `Mako <https://www.makotemplates.org/>`_
templates that ship with the plugin. When none of them fit your needs, you can
supply your own template with the :option:`--template` option:

.. code-block:: bash

    peakrdl raw-header top.rdl -o top.txt --template my_template.mako

When a template is given, the :option:`--format` option is ignored.

The easiest way to write a custom template is to copy one of the bundled
templates (``c.mako``, ``svh.mako``, ``svpkg.mako``, ``ldh.mako``) from the
``peakrdl_rawheader/templates`` directory and adapt it. They show the variables
available in the template namespace — chiefly ``top_name``, ``header_guard``,
``blocks``, ``registers``, ``memories``, ``enums``, and ``reg_types`` — and the
formatting helpers in ``peakrdl_rawheader.utils`` (``fmt_hex``,
``fmt_addr_expr``, ``fmt_idx_expr``, ``fmt_license``, ``fmt_sv_member_type``).

Each entry of ``reg_types`` describes one register type: its ``name``,
``width`` in bits, ``reset`` value, the ``fields`` ordered by LSB, and the
``members`` of a packed struct ordered MSB first, which also include the
reserved gaps between fields. If fields overlap, ``members`` is ``None`` and
``views`` maps ``"r"`` and ``"w"`` to the members of the read and write view
instead (otherwise ``views`` is empty). Each field or member has a ``name``,
``lsb``, ``msb``, ``width``, ``reset`` (``None`` if not constant),
``sw_readable`` and ``sw_writable`` flags, ``encode`` (the name of the encoded
enum, if any), ``enum`` (the same, but only if the enum has the field's width),
and ``reserved`` flag.
