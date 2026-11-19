kb2tf Python API
================

This reference documents kb2tf |release| and is generated from the source code. The command-line
entry points and the main TEI parsing, annotation, and Text-Fabric export
functions are documented below.

Command-line interface
----------------------

.. automodule:: kb2tf.cli
   :members: build_parser, main, cmd_export_xml_tf, cmd_structure_xml
   :undoc-members:

TEI structure and tokenization
------------------------------

.. automodule:: kb2tf.logical
   :members: build_logical_data, write_logical_data

Text-Fabric export
------------------

.. automodule:: kb2tf.export_xml_tf
   :members: export_xml_tf

Optional historical Dutch annotation
-------------------------------------

.. automodule:: kb2tf.pos
   :members: annotate_logical_data
