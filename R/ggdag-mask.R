# use the defaults from `geom_dag_label_repel2()` in the quick plotting
# functions, adding the book font and a deterministic seed
ggdag::ggdag_options_set(
  label_geom = function(...) {
    ggdag::geom_dag_label_repel2(
      ...,
      family = getOption("book.base_family"),
      seed = 10
    )
  }
)

# ggraph hard-codes the hue palette in its discrete edge scales
assignInNamespace(
  "scale_edge_colour_discrete",
  ggokabeito::scale_edge_colour_okabe_ito,
  ns = "ggraph"
)
assignInNamespace(
  "scale_edge_color_discrete",
  ggokabeito::scale_edge_color_okabe_ito,
  ns = "ggraph"
)
