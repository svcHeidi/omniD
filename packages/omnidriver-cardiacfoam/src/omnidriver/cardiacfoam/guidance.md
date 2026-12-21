# cardiacFOAM: what omniD does that a reader would not guess

- **Switching a model switches menus.** Changing `ionicModel` changes the
  menus of `outputVariables.ionic.export`/`debug` and of `activeTensionModel`
  (a Cai-driven model needs a model with a Cai state); changing
  `activeTensionModel` changes those of `outputVariables.activeTension.*`. A
  study that switches either sets those keys too.
- **A map replaces a whole sub-dictionary.** A listed key ending in a
  `<name>` segment (`torso.groundPatches.<patch>`) also takes,
  without that segment, a map such as `{"xMin": 0}`: the case's sub-dictionary
  becomes exactly the map's members. This is how a patch moves between maps.
- **A Purkinje graph is selected, never edited.** No study key addresses the
  `purkinjeGraph` document: write a new graph with a graph tool and select it
  with `graphFile`.
- **An electromechanical case keeps its files per region.** Name a file where
  the case holds it (`constant/electro/ionicProperties:ionicModel`). Files in
  `constant/solid/` are solids4foam's: a study may set their keys, and nothing
  checks them before the solver does.
- **A record mirrors its native case and never calls `./Allrun`.** To do what
  no declared route does, read the native `Allrun`, `regression/regressionTest.sh`
  and `setup/studies/`, then shape one of the record's routes with study values
  and step arguments (a `-dict` you composed, any `-setnumber lc`).
