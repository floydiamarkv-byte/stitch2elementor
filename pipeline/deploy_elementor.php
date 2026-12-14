<?php
/**
 * Plugin Name: S2E Deploy Executor (mu-plugin)
 * Description: Aplica _elementor_data (y opcionalmente _elementor_page_settings array PHP)
 *              desde uploads/s2e_payloads/ con verificación SHA256, respaldo automático
 *              y limpieza de Element Caching v4.4. Solo invocable vía WP-CLI / Novamira.
 */
if (!defined('ABSPATH')) exit;

function s2e_deploy($post_id, $payload_rel_path, $expected_sha256, $page_settings_rel_path = '', $deploy_marker = '') {
    if (!defined('WP_CLI') || !WP_CLI) {
        return new WP_Error('s2e_denied', 'Solo ejecutable vía WP-CLI');
    }
    $post_id = (int) $post_id;
    $base = realpath(WP_CONTENT_DIR . '/uploads/s2e_payloads');
    $real = realpath(ABSPATH . ltrim($payload_rel_path, '/'));
    if (!$base || !$real || strpos($real, $base) !== 0) {
        return new WP_Error('s2e_path', 'Payload fuera de uploads/s2e_payloads/');
    }
    $json = file_get_contents($real);
    if ($json === false || hash('sha256', $json) !== strtolower($expected_sha256)) {
        return new WP_Error('s2e_hash', 'SHA256 no coincide — transporte corrupto o payload equivocado');
    }
    $data = json_decode($json, true);
    if (!is_array($data)) {
        return new WP_Error('s2e_json', 'JSON inválido');
    }

    // Defensa en profundidad: respaldo en meta además del respaldo E4.0 del pipeline
    $prev = get_post_meta($post_id, '_elementor_data', true);
    if ($prev) {
        update_post_meta($post_id, '_elementor_data_backup_s2e', $prev);
    }

    // L7 (#vetado): wp_slash() obligatorio sobre _elementor_data
    update_post_meta($post_id, '_elementor_data', wp_slash(wp_json_encode($data)));
    update_post_meta($post_id, '_elementor_edit_mode', 'builder');
    if (!get_post_meta($post_id, '_wp_page_template', true)) {
        update_post_meta($post_id, '_wp_page_template', 'elementor_canvas');
    }

    // L7/L24 (#vetado): _elementor_page_settings SIEMPRE como array PHP asociativo
    if (!empty($page_settings_rel_path)) {
        $ps_real = realpath(ABSPATH . ltrim($page_settings_rel_path, '/'));
        if ($ps_real && strpos($ps_real, $base) === 0) {
            $ps_arr = json_decode((string) file_get_contents($ps_real), true);
            if (is_array($ps_arr)) {
                update_post_meta($post_id, '_elementor_page_settings', $ps_arr);
            }
        }
    }

    if (!empty($deploy_marker)) {
        update_post_meta($post_id, '_s2e_deploy_marker', sanitize_text_field($deploy_marker));
    }

    // L12 (Elementor 4.4+): invalidar CSS compilado y Element Caching del post
    delete_post_meta($post_id, '_elementor_css');
    delete_post_meta($post_id, '_elementor_element_cache');
    return 'deployed';
}
