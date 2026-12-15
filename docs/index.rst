EPSM Database API reference
===========================

Start with the `README <https://github.com/SB-Chalmers/epsm_db#readme>`_ and the
`stock API guide <https://github.com/SB-Chalmers/epsm_db/blob/main/docs/stock_api.md>`_.
Use this reference when you need the details of an input, result or operation.
Reading needs a published database; nothing here connects on import.

Reading the database
--------------------

.. autoclass:: epsm_db.Database
   :members: stock, record, building, features, extract, status, sources, coverage, snapshots, snapshot, boundaries

.. autoclass:: epsm_db.Stock
   :members: describe, catalogue, within_radius, cell, matrix, records, iter_records, record, frame, component_frame, extract, ventilation_counts, epc_heating, plot_heating, plot_atemp, to_epsm, iter_epsm

.. autoclass:: epsm_db.StockCell
   :members: archetype, archetype_slot, iter_records

Building records
----------------

.. autoclass:: epsm_db.BuildingRecord
   :members: summary, completeness, to_dict, from_dict, atemp_m2, storeys, basement_storeys, selected_certificate, single_building_epc, observation, temporal_warnings

.. autoclass:: epsm_db.Receipt
   :members: summary, completeness, report, to_dict, to_json

.. autoclass:: epsm_db.BuildingType
   :members: archetype_category

Building and publishing the lake
--------------------------------

.. autoclass:: epsm_db.Lake
   :members: initialize, migrate, ingest, link, publish, create_snapshot, status, features, extract

Errors
------

.. autoexception:: epsm_db.PublicationPendingError

.. autoexception:: epsm_db.RecordNotFoundError

.. autoexception:: epsm_db.BoundaryUnavailableError

.. autoexception:: epsm_db.SnapshotMismatchError

.. autoexception:: epsm_db.SnapshotUnavailableError
