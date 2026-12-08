export type Json =
  | string
  | number
  | boolean
  | null
  | { [key: string]: Json | undefined }
  | Json[]

export type Database = {
  // Allows to automatically instantiate createClient with right options
  // instead of createClient<Database, { PostgrestVersion: 'XX' }>(URL, KEY)
  __InternalSupabase: {
    PostgrestVersion: "17.1"
  }
  private: {
    Tables: {
      [_ in never]: never
    }
    Views: {
      [_ in never]: never
    }
    Functions: {
      admin_enqueue_balance_adjustment_v1: {
        Args: {
          p_delta: number
          p_reason: string
          p_request_id: string
          p_user_id: string
        }
        Returns: Json
      }
      admin_retry_failed_financial_event_v1: {
        Args: { p_request_id: string }
        Returns: Json
      }
      admin_review_transaction_v1: {
        Args: {
          p_admin_note?: string
          p_decision: string
          p_request_id: string
          p_transaction_id: string
        }
        Returns: Json
      }
      apply_financial_event_now_v1: {
        Args: { p_expected_account_version: number; p_request_id: string }
        Returns: Json
      }
      is_active_management_viewer_v1: {
        Args: Record<PropertyKey, never>
        Returns: boolean
      }
      request_deposit_v1: {
        Args: {
          p_amount: number
          p_request_id: string
          p_transaction_hash: string
          p_wallet_id: string
        }
        Returns: Json
      }
      request_withdrawal_v1: {
        Args: {
          p_amount: number
          p_destination_address: string
          p_network: string
          p_request_id: string
        }
        Returns: Json
      }
    }
    Enums: {
      [_ in never]: never
    }
    CompositeTypes: {
      [_ in never]: never
    }
  }
  public: {
    Tables: {
      balance_history: {
        Row: {
          account_id: string
          changed_at: string
          changed_by: string | null
          id: string
          new_balance: number
          old_balance: number
          order_id: string | null
          reason: string
          request_id: string | null
          user_id: string
        }
        ComputedFields: never
        Insert: {
          account_id: string
          changed_at?: string
          changed_by?: string | null
          id?: string
          new_balance: number
          old_balance: number
          order_id?: string | null
          reason: string
          request_id?: string | null
          user_id: string
        }
        Update: {
          account_id?: string
          changed_at?: string
          changed_by?: string | null
          id?: string
          new_balance?: number
          old_balance?: number
          order_id?: string | null
          reason?: string
          request_id?: string | null
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "balance_history_account_id_user_id_fkey"
            columns: ["account_id", "user_id"]
            isOneToOne: false
            referencedRelation: "trading_accounts"
            referencedColumns: ["id", "user_id"]
          },
          {
            foreignKeyName: "balance_history_changed_by_fkey"
            columns: ["changed_by"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "balance_history_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "balance_history_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      financial_events: {
        Row: {
          attempts: number
          completed_at: string | null
          created_at: string
          event_type: string
          id: string
          last_attempt_at: string | null
          last_error: string | null
          lease_expires_at: string | null
          locked_at: string | null
          max_attempts: number
          next_attempt_at: string
          payload: NonNullable<Json>
          request_id: string
          requested_by: string | null
          result: NonNullable<Json>
          status: string
          transaction_id: string | null
          updated_at: string
          user_id: string
          worker_id: string | null
        }
        ComputedFields: never
        Insert: {
          attempts?: number
          completed_at?: string | null
          created_at?: string
          event_type: string
          id?: string
          last_attempt_at?: string | null
          last_error?: string | null
          lease_expires_at?: string | null
          locked_at?: string | null
          max_attempts?: number
          next_attempt_at?: string
          payload?: NonNullable<Json>
          request_id: string
          requested_by?: string | null
          result?: NonNullable<Json>
          status?: string
          transaction_id?: string | null
          updated_at?: string
          user_id: string
          worker_id?: string | null
        }
        Update: {
          attempts?: number
          completed_at?: string | null
          created_at?: string
          event_type?: string
          id?: string
          last_attempt_at?: string | null
          last_error?: string | null
          lease_expires_at?: string | null
          locked_at?: string | null
          max_attempts?: number
          next_attempt_at?: string
          payload?: NonNullable<Json>
          request_id?: string
          requested_by?: string | null
          result?: NonNullable<Json>
          status?: string
          transaction_id?: string | null
          updated_at?: string
          user_id?: string
          worker_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "financial_events_requested_by_fkey"
            columns: ["requested_by"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "financial_events_transaction_id_fkey"
            columns: ["transaction_id"]
            isOneToOne: false
            referencedRelation: "transactions"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "financial_events_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      instruments: {
        Row: {
          contract_size: number
          created_at: string
          display_name: string
          enabled: boolean
          kind: string
          max_size: number
          min_size: number
          price_precision: number
          step_size: number
          symbol: string
          updated_at: string
        }
        ComputedFields: never
        Insert: {
          contract_size: number
          created_at?: string
          display_name: string
          enabled?: boolean
          kind: string
          max_size?: number
          min_size?: number
          price_precision: number
          step_size?: number
          symbol: string
          updated_at?: string
        }
        Update: {
          contract_size?: number
          created_at?: string
          display_name?: string
          enabled?: boolean
          kind?: string
          max_size?: number
          min_size?: number
          price_precision?: number
          step_size?: number
          symbol?: string
          updated_at?: string
        }
        Relationships: []
      }
      liquidation_events: {
        Row: {
          account_id: string
          attempts: number
          completed_at: string | null
          created_at: string
          id: string
          last_attempt_at: string | null
          last_error: string | null
          lease_expires_at: string | null
          locked_at: string | null
          max_attempts: number
          next_attempt_at: string
          payload: NonNullable<Json>
          reason: string
          request_id: string
          result: NonNullable<Json>
          status: string
          updated_at: string
          user_id: string
          worker_id: string | null
        }
        ComputedFields: never
        Insert: {
          account_id: string
          attempts?: number
          completed_at?: string | null
          created_at?: string
          id?: string
          last_attempt_at?: string | null
          last_error?: string | null
          lease_expires_at?: string | null
          locked_at?: string | null
          max_attempts?: number
          next_attempt_at?: string
          payload?: NonNullable<Json>
          reason?: string
          request_id: string
          result?: NonNullable<Json>
          status?: string
          updated_at?: string
          user_id: string
          worker_id?: string | null
        }
        Update: {
          account_id?: string
          attempts?: number
          completed_at?: string | null
          created_at?: string
          id?: string
          last_attempt_at?: string | null
          last_error?: string | null
          lease_expires_at?: string | null
          locked_at?: string | null
          max_attempts?: number
          next_attempt_at?: string
          payload?: NonNullable<Json>
          reason?: string
          request_id?: string
          result?: NonNullable<Json>
          status?: string
          updated_at?: string
          user_id?: string
          worker_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "liquidation_events_account_id_user_id_fkey"
            columns: ["account_id", "user_id"]
            isOneToOne: false
            referencedRelation: "trading_accounts"
            referencedColumns: ["id", "user_id"]
          },
        ]
      }
      order_events: {
        Row: {
          attempts: number
          completed_at: string | null
          created_at: string
          event_type: string
          id: string
          last_attempt_at: string | null
          last_error: string | null
          lease_expires_at: string | null
          locked_at: string | null
          max_attempts: number
          next_attempt_at: string
          order_id: string | null
          payload: NonNullable<Json>
          request_id: string
          result: NonNullable<Json>
          status: string
          updated_at: string
          user_id: string
          worker_id: string | null
        }
        ComputedFields: never
        Insert: {
          attempts?: number
          completed_at?: string | null
          created_at?: string
          event_type: string
          id?: string
          last_attempt_at?: string | null
          last_error?: string | null
          lease_expires_at?: string | null
          locked_at?: string | null
          max_attempts?: number
          next_attempt_at?: string
          order_id?: string | null
          payload?: NonNullable<Json>
          request_id: string
          result?: NonNullable<Json>
          status?: string
          updated_at?: string
          user_id: string
          worker_id?: string | null
        }
        Update: {
          attempts?: number
          completed_at?: string | null
          created_at?: string
          event_type?: string
          id?: string
          last_attempt_at?: string | null
          last_error?: string | null
          lease_expires_at?: string | null
          locked_at?: string | null
          max_attempts?: number
          next_attempt_at?: string
          order_id?: string | null
          payload?: NonNullable<Json>
          request_id?: string
          result?: NonNullable<Json>
          status?: string
          updated_at?: string
          user_id?: string
          worker_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "order_events_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_events_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      orders: {
        Row: {
          account_id: string
          cancel_reason: string | null
          client_request_id: string | null
          close_reason: string | null
          closed_at: string | null
          commission: number
          created_at: string
          entry_price: number | null
          execution_request_id: string | null
          exit_price: number | null
          filled_at: string | null
          id: string
          leverage: number
          liquidation_id: string | null
          margin: number
          order_type: string
          pending_price: number | null
          pnl: number
          reject_reason: string | null
          side: string
          size: number
          status: string
          stop_loss: number | null
          symbol: string
          take_profit: number | null
          updated_at: string
          user_id: string
          version: number
        }
        ComputedFields: never
        Insert: {
          account_id: string
          cancel_reason?: string | null
          client_request_id?: string | null
          close_reason?: string | null
          closed_at?: string | null
          commission?: number
          created_at?: string
          entry_price?: number | null
          execution_request_id?: string | null
          exit_price?: number | null
          filled_at?: string | null
          id?: string
          leverage?: number
          liquidation_id?: string | null
          margin?: number
          order_type: string
          pending_price?: number | null
          pnl?: number
          reject_reason?: string | null
          side: string
          size: number
          status?: string
          stop_loss?: number | null
          symbol: string
          take_profit?: number | null
          updated_at?: string
          user_id: string
          version?: number
        }
        Update: {
          account_id?: string
          cancel_reason?: string | null
          client_request_id?: string | null
          close_reason?: string | null
          closed_at?: string | null
          commission?: number
          created_at?: string
          entry_price?: number | null
          execution_request_id?: string | null
          exit_price?: number | null
          filled_at?: string | null
          id?: string
          leverage?: number
          liquidation_id?: string | null
          margin?: number
          order_type?: string
          pending_price?: number | null
          pnl?: number
          reject_reason?: string | null
          side?: string
          size?: number
          status?: string
          stop_loss?: number | null
          symbol?: string
          take_profit?: number | null
          updated_at?: string
          user_id?: string
          version?: number
        }
        Relationships: [
          {
            foreignKeyName: "orders_account_owner_fk"
            columns: ["account_id", "user_id"]
            isOneToOne: false
            referencedRelation: "trading_accounts"
            referencedColumns: ["id", "user_id"]
          },
          {
            foreignKeyName: "orders_symbol_fkey"
            columns: ["symbol"]
            isOneToOne: false
            referencedRelation: "instruments"
            referencedColumns: ["symbol"]
          },
        ]
      }
      profiles: {
        Row: {
          created_at: string
          email: string | null
          full_name: string | null
          id: string
          is_active: boolean
          role: string
          updated_at: string
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          email?: string | null
          full_name?: string | null
          id: string
          is_active?: boolean
          role?: string
          updated_at?: string
        }
        Update: {
          created_at?: string
          email?: string | null
          full_name?: string | null
          id?: string
          is_active?: boolean
          role?: string
          updated_at?: string
        }
        Relationships: []
      }
      trading_accounts: {
        Row: {
          account_version: number
          balance: number
          created_at: string
          equity: number
          floating_pnl: number
          free_margin: number
          id: string
          is_active: boolean
          leverage: number
          liquidated_at: string | null
          liquidation_id: string | null
          liquidation_status: string
          margin_level: number | null
          pending_margin: number
          updated_at: string
          used_margin: number
          user_id: string
        }
        ComputedFields: never
        Insert: {
          account_version?: number
          balance?: number
          created_at?: string
          equity?: number
          floating_pnl?: number
          free_margin?: number
          id?: string
          is_active?: boolean
          leverage?: number
          liquidated_at?: string | null
          liquidation_id?: string | null
          liquidation_status?: string
          margin_level?: number | null
          pending_margin?: number
          updated_at?: string
          used_margin?: number
          user_id: string
        }
        Update: {
          account_version?: number
          balance?: number
          created_at?: string
          equity?: number
          floating_pnl?: number
          free_margin?: number
          id?: string
          is_active?: boolean
          leverage?: number
          liquidated_at?: string | null
          liquidation_id?: string | null
          liquidation_status?: string
          margin_level?: number | null
          pending_margin?: number
          updated_at?: string
          used_margin?: number
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "trading_accounts_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: true
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      transactions: {
        Row: {
          admin_note: string | null
          amount: number
          applied_at: string | null
          balance_at_request: number
          balance_request_id: string | null
          created_at: string
          currency: string
          deposit_wallet_address: string | null
          description: string | null
          destination_address: string | null
          id: string
          network: string
          refunded_at: string | null
          reviewed_at: string | null
          reviewed_by: string | null
          status: string
          transaction_hash: string | null
          type: string
          updated_at: string
          user_email: string
          user_id: string
          wallet_id: string | null
        }
        ComputedFields: never
        Insert: {
          admin_note?: string | null
          amount: number
          applied_at?: string | null
          balance_at_request: number
          balance_request_id?: string | null
          created_at?: string
          currency?: string
          deposit_wallet_address?: string | null
          description?: string | null
          destination_address?: string | null
          id?: string
          network: string
          refunded_at?: string | null
          reviewed_at?: string | null
          reviewed_by?: string | null
          status?: string
          transaction_hash?: string | null
          type: string
          updated_at?: string
          user_email: string
          user_id: string
          wallet_id?: string | null
        }
        Update: {
          admin_note?: string | null
          amount?: number
          applied_at?: string | null
          balance_at_request?: number
          balance_request_id?: string | null
          created_at?: string
          currency?: string
          deposit_wallet_address?: string | null
          description?: string | null
          destination_address?: string | null
          id?: string
          network?: string
          refunded_at?: string | null
          reviewed_at?: string | null
          reviewed_by?: string | null
          status?: string
          transaction_hash?: string | null
          type?: string
          updated_at?: string
          user_email?: string
          user_id?: string
          wallet_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "transactions_reviewed_by_fkey"
            columns: ["reviewed_by"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "transactions_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "transactions_wallet_id_fkey"
            columns: ["wallet_id"]
            isOneToOne: false
            referencedRelation: "wallets"
            referencedColumns: ["id"]
          },
        ]
      }
      wallets: {
        Row: {
          created_at: string
          currency: string
          display_order: number
          id: string
          image_url: string | null
          is_active: boolean
          name: string
          network: string
          updated_at: string
          wallet_address: string
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          currency?: string
          display_order?: number
          id?: string
          image_url?: string | null
          is_active?: boolean
          name: string
          network: string
          updated_at?: string
          wallet_address: string
        }
        Update: {
          created_at?: string
          currency?: string
          display_order?: number
          id?: string
          image_url?: string | null
          is_active?: boolean
          name?: string
          network?: string
          updated_at?: string
          wallet_address?: string
        }
        Relationships: []
      }
    }
    Views: {
      [_ in never]: never
    }
    Functions: {
      admin_enqueue_balance_adjustment_v1: {
        Args: {
          p_delta: number
          p_reason: string
          p_request_id: string
          p_user_id: string
        }
        Returns: Json
      }
      admin_retry_failed_financial_event_v1: {
        Args: { p_request_id: string }
        Returns: Json
      }
      admin_review_transaction_v1: {
        Args: {
          p_admin_note?: string
          p_decision: string
          p_request_id: string
          p_transaction_id: string
        }
        Returns: Json
      }
      engine_apply_financial_event_v1: {
        Args: {
          p_expected_account_version: number
          p_reject_reason?: string
          p_request_id: string
          p_worker_id: string
        }
        Returns: Json
      }
      engine_bootstrap_account_v1: {
        Args: { p_user_id: string }
        Returns: Json
      }
      engine_claim_financial_events_v1: {
        Args: {
          p_batch_size?: number
          p_lease_seconds?: number
          p_worker_id: string
        }
        Returns: {
          attempts: number
          completed_at: string | null
          created_at: string
          event_type: string
          id: string
          last_attempt_at: string | null
          last_error: string | null
          lease_expires_at: string | null
          locked_at: string | null
          max_attempts: number
          next_attempt_at: string
          payload: NonNullable<Json>
          request_id: string
          requested_by: string | null
          result: NonNullable<Json>
          status: string
          transaction_id: string | null
          updated_at: string
          user_id: string
          worker_id: string | null
        }[]
        SetofOptions: {
          from: "*"
          to: "financial_events"
          isOneToOne: false
          isSetofReturn: true
        }
      }
      engine_complete_financial_event_v1: {
        Args: {
          p_account_snapshot: Json
          p_expected_account_version: number
          p_outcome: string
          p_reason: string
          p_request_id: string
          p_worker_id: string
        }
        Returns: Json
      }
      engine_fail_financial_event_v1: {
        Args: {
          p_error: string
          p_request_id: string
          p_retry_delay_seconds?: number
          p_worker_id: string
        }
        Returns: Json
      }
      engine_register_order_intent_v1: {
        Args: { p_intent: Json }
        Returns: Json
      }
      engine_reject_order_intent_v1: {
        Args: { p_error: string; p_request_id: string; p_user_id: string }
        Returns: Json
      }
      engine_renew_financial_event_v1: {
        Args: {
          p_lease_seconds?: number
          p_request_id: string
          p_worker_id: string
        }
        Returns: Json
      }
      request_deposit_v1: {
        Args: {
          p_amount: number
          p_request_id: string
          p_transaction_hash: string
          p_wallet_id: string
        }
        Returns: Json
      }
      request_withdrawal_v1: {
        Args: {
          p_amount: number
          p_destination_address: string
          p_network: string
          p_request_id: string
        }
        Returns: Json
      }
      sync_engine_liquidation_result_v1: {
        Args: { p_sync_payload: Json }
        Returns: Json
      }
      sync_engine_order_result_v1: {
        Args: { p_sync_payload: Json }
        Returns: Json
      }
      sync_engine_pending_fill_v1: {
        Args: { p_sync_payload: Json }
        Returns: Json
      }
    }
    Enums: {
      [_ in never]: never
    }
    CompositeTypes: {
      [_ in never]: never
    }
  }
}

type DatabaseWithoutInternals = Omit<Database, "__InternalSupabase">

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] &
        DefaultSchema["Views"])
    ? (DefaultSchema["Tables"] &
        DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
        Row: infer R
      }
      ? R
      : never
    : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Insert: infer I
      }
      ? I
      : never
    : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Update: infer U
      }
      ? U
      : never
    : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends (DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never) = never,
> = DefaultSchemaEnumNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
    ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
    : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends (PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never) = never,
> = PublicCompositeTypeNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
    ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
    : never

export const Constants = {
  private: {
    Enums: {},
  },
  public: {
    Enums: {},
  },
} as const
